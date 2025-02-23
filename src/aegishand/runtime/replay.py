"""
Replay a landmark recording through the real gesture session.

Replay runs the same recognizers, gate, profile, dispatcher, safety checks
and cooldowns as a live run, but the controllers are dry-run stand-ins that
only note what they were asked to do. Nothing is imported from PyAutoGUI and
no camera or window is opened. Control is treated as granted, so the report
shows what would have reached the desktop with ``--cursor --control``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from aegishand.camera.camera_stream import CameraFrame
from aegishand.control.actions import SYSTEM_ACTIONS
from aegishand.control.mouse_controller import CursorPosition
from aegishand.control.system_controller import SystemActionResult
from aegishand.gestures.rule_based_recognizer import RuleBasedGestureRecognizer
from aegishand.gestures.two_hand_recognizer import TwoHandGestureRecognizer
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.runtime.gesture_runtime import EMERGENCY_KEY, QUIT_KEY, GestureSession, run_session_loop
from aegishand.runtime.recording import Recording, RecordingError
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.ui.hud import HUDStatus
from aegishand.vision.hand_tracker import HandTrackingResult

# Calls that never count as a trigger: they follow a hand that is already acting.
NOT_TRIGGERS = frozenset({"move_cursor", "end_drag"})

# Calls that repeat while a gesture is held. A run of them counts as one trigger
# until the gap is longer than any repeat cooldown (brightness is the longest, 0.85 s).
REPEATING_CALLS = frozenset({"scroll", "volume_up", "volume_down", "brightness_up", "brightness_down"})
REPEAT_GAP_SECONDS = 1.0


@dataclass(frozen=True)
class DesktopCall:
    time: float
    action: str


@dataclass(frozen=True)
class ReplayReport:
    steps: int
    missing_frames: int
    duration: float
    emergency_stop_time: float | None
    calls: tuple[DesktopCall, ...]

    def count(self, action: str) -> int:
        return sum(1 for call in self.calls if call.action == action)

    def counts(self) -> dict[str, int]:
        return dict(Counter(call.action for call in self.calls))

    def trigger_counts(self) -> dict[str, int]:
        counts: Counter[str] = Counter()
        last_time: dict[str, float] = {}

        for call in self.calls:
            if call.action in NOT_TRIGGERS:
                continue

            previous = last_time.get(call.action)
            last_time[call.action] = call.time

            if call.action in REPEATING_CALLS and previous is not None and call.time - previous <= REPEAT_GAP_SECONDS:
                continue

            counts[call.action] += 1

        return dict(counts)

    def triggers(self) -> int:
        return sum(self.trigger_counts().values())

    def triggers_per_minute(self) -> float | None:
        if self.duration <= 0:
            return None

        return self.triggers() * 60 / self.duration


class DryRunMouse:
    """Stands in for MouseController and notes each call instead of moving the mouse."""

    desktop_control_enabled = True

    def __init__(self, record: Callable[[str], None]) -> None:
        self._record = record
        self.drag_active = False

    def preview_target(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return CursorPosition(x=round(normalized_x * 1000), y=round(normalized_y * 1000))

    def move_to(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        self._record("move_cursor")
        return self.preview_target(normalized_x, normalized_y)

    def left_click(self) -> bool:
        self._record("left_click")
        return True

    def right_click(self) -> bool:
        self._record("right_click")
        return True

    def start_drag(self) -> bool:
        if self.drag_active:
            return False

        self.drag_active = True
        self._record("drag")
        return True

    def update_drag(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return self.preview_target(normalized_x, normalized_y)

    def end_drag(self) -> bool:
        if not self.drag_active:
            return False

        self.drag_active = False
        self._record("end_drag")
        return True

    def scroll(self, amount: int) -> bool:
        self._record("scroll")
        return True


class DryRunSystem:
    """Stands in for SystemController: every system action is noted and reported as done."""

    desktop_control_enabled = True

    def __init__(self, record: Callable[[str], None]) -> None:
        self._record = record

    def __getattr__(self, name: str) -> Callable[[], SystemActionResult]:
        if name not in SYSTEM_ACTIONS:
            raise AttributeError(name)

        def run() -> SystemActionResult:
            self._record(name)
            return SystemActionResult(executed=True, message=f"{name} (dry run).")

        return run


class _NoHUD:
    def draw(self, frame: Any, result: HandTrackingResult, status: HUDStatus) -> Any:
        return frame


class _RecordedRun:
    """Plays the recorded camera, tracker, keys and clock back to the runtime loop, one step per pass."""

    def __init__(self, recording: Recording) -> None:
        self._steps = recording.steps
        self._index = -1
        self.now = self._steps[0].time if self._steps else 0.0

    def time(self) -> float:
        return self.now

    def read(self) -> CameraFrame | None:
        self._index += 1

        if self._index >= len(self._steps):
            return None

        step = self._steps[self._index]
        self.now = step.time

        if step.result is None:
            return None

        return CameraFrame(
            image=None,
            timestamp=step.time,
            fps=0.0,
            width=step.result.frame_width,
            height=step.result.frame_height,
        )

    def process_frame(self, image: Any) -> HandTrackingResult:
        result = self._steps[self._index].result
        assert result is not None
        return result

    def show(self, frame: Any) -> None:
        return None

    def poll_key(self, delay_ms: int = 1) -> int:
        # After the last step the run closes as if Q were pressed.
        if self._index >= len(self._steps):
            return QUIT_KEY

        return self._steps[self._index].key


def replay_recording(
    recording: Recording,
    profile_manager: ProfileManager,
    action_policy: ActionPolicy | None = None,
    safe_mode: bool = True,
    gesture_confirm_frames: int = 3,
) -> ReplayReport:
    run = _RecordedRun(recording)
    calls: list[DesktopCall] = []

    def record(action: str) -> None:
        calls.append(DesktopCall(time=run.time(), action=action))

    mode_manager = ModeManager()

    try:
        mode_manager.set_mode(recording.mode)
    except ValueError as exc:
        raise RecordingError(f"Recording starts in unknown mode '{recording.mode}'.") from exc

    safety_manager = SafetyManager(safe_mode=safe_mode, require_permission=True)
    safety_manager.request_control_permission()

    session = GestureSession(
        mode_manager=mode_manager,
        profile_manager=profile_manager,
        safety_manager=safety_manager,
        cooldown_manager=CooldownManager(default_seconds=0.0, clock=run.time),
        recognizer=RuleBasedGestureRecognizer(),
        two_hand_recognizer=TwoHandGestureRecognizer(),
        hud=_NoHUD(),
        mouse_controller=DryRunMouse(record),
        system_controller=DryRunSystem(record),
        gesture_confirm_frames=gesture_confirm_frames,
        action_policy=action_policy,
    )

    # The recording already ends where a camera timeout would have ended the live run.
    run_session_loop(session, run, run, run, camera_timeout_seconds=float("inf"), clock=run.time)

    emergency_stop_time = next((step.time for step in recording.steps if step.key == EMERGENCY_KEY), None)

    return ReplayReport(
        steps=len(recording.steps),
        missing_frames=sum(1 for step in recording.steps if step.result is None),
        duration=recording.duration,
        emergency_stop_time=emergency_stop_time,
        calls=tuple(calls),
    )
