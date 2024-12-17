"""Test doubles shared by runtime tests. None of them touch a real device."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from aegishand.camera.camera_stream import CameraFrame
from aegishand.control.mouse_controller import CursorPosition
from aegishand.gestures.gesture_types import GestureType, RecognizedGesture
from aegishand.vision.hand_tracker import HandTrackingResult
from aegishand.vision.landmark_utils import NormalizedLandmark


@dataclass(frozen=True)
class FakeHand:
    handedness: str = "Right"
    confidence: float = 0.95
    landmarks: tuple[NormalizedLandmark, ...] = field(
        default_factory=lambda: tuple(
            NormalizedLandmark(index=i, x=0.4, y=0.3, z=0.0) for i in range(21)
        )
    )


def make_posed_hand(
    *,
    thumb: bool,
    index: bool,
    middle: bool,
    ring: bool,
    pinky: bool,
    pinch: bool = False,
) -> FakeHand:
    """A right hand whose landmarks the rule-based recognizer reads as the given finger pose."""
    landmarks = [NormalizedLandmark(index=i, x=0.5, y=0.6, z=0.0) for i in range(21)]

    def set_finger(tip: int, pip: int, extended: bool) -> None:
        landmarks[pip] = NormalizedLandmark(index=pip, x=0.5, y=0.50, z=0.0)
        landmarks[tip] = NormalizedLandmark(index=tip, x=0.5, y=0.30 if extended else 0.62, z=0.0)

    landmarks[3] = NormalizedLandmark(index=3, x=0.45, y=0.55, z=0.0)
    landmarks[4] = NormalizedLandmark(index=4, x=0.35 if thumb else 0.48, y=0.55, z=0.0)

    set_finger(8, 6, index)
    set_finger(12, 10, middle)
    set_finger(16, 14, ring)
    set_finger(20, 18, pinky)

    if pinch:
        landmarks[4] = NormalizedLandmark(index=4, x=0.42, y=0.42, z=0.0)
        landmarks[8] = NormalizedLandmark(index=8, x=0.44, y=0.44, z=0.0)

    return FakeHand(handedness="Right", confidence=0.95, landmarks=tuple(landmarks))


class FakeMouse:
    def __init__(self, desktop_control_enabled: bool = True) -> None:
        self.desktop_control_enabled = desktop_control_enabled
        self.drag_active = False
        self.left_clicks = 0
        self.right_clicks = 0
        self.scroll_amounts: list[int] = []
        self.mouse_up_count = 0
        self.drag_starts = 0

    def preview_target(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return CursorPosition(x=int(normalized_x * 1000), y=int(normalized_y * 1000))

    def move_to(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return self.preview_target(normalized_x, normalized_y)

    def left_click(self) -> bool:
        self.left_clicks += 1
        return True

    def right_click(self) -> bool:
        self.right_clicks += 1
        return True

    def start_drag(self) -> bool:
        if self.drag_active:
            return False
        self.drag_active = True
        self.drag_starts += 1
        return True

    def update_drag(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return self.preview_target(normalized_x, normalized_y)

    def end_drag(self) -> bool:
        if not self.drag_active:
            return False
        self.drag_active = False
        self.mouse_up_count += 1
        return True

    def scroll(self, amount: int) -> bool:
        self.scroll_amounts.append(amount)
        return True

    def reset_smoothing(self) -> None:
        return None


def make_frame() -> CameraFrame:
    return CameraFrame(image=np.zeros((480, 640, 3), dtype=np.uint8), timestamp=0.0, fps=30.0, width=640, height=480)


class FakeCamera:
    """Yields scripted frames. ``None`` entries model a dropped frame."""

    MAX_READS = 500

    def __init__(self, frames: list[CameraFrame | None]) -> None:
        self._frames = list(frames)
        self.reads = 0

    def read(self) -> CameraFrame | None:
        self.reads += 1
        if self.reads > self.MAX_READS:
            raise AssertionError("runtime loop kept reading without stopping")
        if self._frames:
            return self._frames.pop(0)
        return None


class FakeTracker:
    def __init__(self, hands: tuple[Any, ...] = (FakeHand(),), fail_after: int | None = None) -> None:
        self.hands = hands
        self.fail_after = fail_after
        self.calls = 0

    def process_frame(self, image: Any) -> HandTrackingResult:
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise RuntimeError("tracker failure")
        return HandTrackingResult(hands=self.hands, frame_width=640, frame_height=480, timestamp=0.0)


class ScriptedTracker:
    """Returns hands per frame from a script; ``()`` means no hand that frame."""

    def __init__(self, hands_per_frame: list[tuple[Any, ...]]) -> None:
        self._script = list(hands_per_frame)

    def process_frame(self, image: Any) -> HandTrackingResult:
        hands = self._script.pop(0) if self._script else (FakeHand(),)
        return HandTrackingResult(hands=hands, frame_width=640, frame_height=480, timestamp=0.0)


class ScriptedRecognizer:
    """Returns one scripted gesture per call, then repeats the last one."""

    def __init__(self, gestures: list[GestureType], confidence: float = 0.95) -> None:
        self._gestures = list(gestures)
        self._confidence = confidence

    def recognize(self, hand: Any) -> RecognizedGesture:
        if hand is None:
            return RecognizedGesture.no_hand()
        gesture = self._gestures.pop(0) if len(self._gestures) > 1 else self._gestures[0]
        return RecognizedGesture(gesture=gesture, confidence=self._confidence)


class ScriptedTwoHands:
    """Returns a scripted two-hand gesture (or None) per frame."""

    def __init__(self, script: list[GestureType | None]) -> None:
        self._script = list(script)

    def recognize(self, hands: tuple[Any, ...]) -> RecognizedGesture | None:
        gesture = self._script.pop(0) if self._script else None
        return None if gesture is None else RecognizedGesture(gesture=gesture, confidence=0.9)


class NoTwoHands:
    def recognize(self, hands: tuple[Any, ...]) -> RecognizedGesture | None:
        return None


class FakeDisplay:
    """Records shown frames and returns scripted key codes (-1 = no key)."""

    def __init__(self, keys: list[int], on_poll: Any = None) -> None:
        self._keys = list(keys)
        self._on_poll = on_poll
        self.shown = 0
        self.delays: list[int] = []

    def show(self, frame: Any) -> None:
        self.shown += 1

    def poll_key(self, delay_ms: int = 1) -> int:
        self.delays.append(delay_ms)
        if self._on_poll is not None:
            self._on_poll()
        return self._keys.pop(0) if self._keys else ord("q")


class PassThroughHUD:
    def draw(self, frame: Any, result: Any, status: Any) -> Any:
        self.last_status = status
        return frame


class FakeClock:
    """Advances by ``step`` seconds on every reading."""

    def __init__(self, step: float = 0.5) -> None:
        self.now = 0.0
        self.step = step

    def __call__(self) -> float:
        self.now += self.step
        return self.now


class RecordingEventLogger:
    enabled = True

    def __init__(self) -> None:
        self.events: list[tuple[str, str, dict[str, Any]]] = []

    def log(self, event_type: str, message: str, **data: Any) -> None:
        self.events.append((event_type, message, data))

    def of_type(self, event_type: str) -> list[tuple[str, str, dict[str, Any]]]:
        return [event for event in self.events if event[0] == event_type]
