from __future__ import annotations

import re
import time
from collections.abc import Callable
from logging import Logger
from typing import Any, Protocol

from aegishand.camera.camera_stream import CameraFrame, CameraStream, CameraStreamConfig, CameraStreamError
from aegishand.control.action_dispatcher import ActionDispatcher, ActionDispatchResult
from aegishand.control.actions import PAUSE_ACTIONS
from aegishand.control.mouse_controller import MouseController
from aegishand.control.system_controller import SystemController
from aegishand.diagnostics.event_logger import DiagnosticEventLogger
from aegishand.drawing.air_canvas import AirCanvas
from aegishand.gestures.gesture_gate import GestureGate
from aegishand.gestures.gesture_types import GestureType, RecognizedGesture
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.ui.display import KEY_ESCAPE, NO_KEY, Display, OpenCVDisplay
from aegishand.ui.hud import HUDStatus
from aegishand.vision.hand_tracker import (
    HandTrackerConfig,
    HandTrackingResult,
    MediaPipeHandTracker,
)
from aegishand.vision.landmark_utils import get_landmark

WINDOW_TITLE = "AegisHand AI Gesture Runtime"
ZOOM_GESTURES = frozenset({GestureType.TWO_HAND_ZOOM_IN, GestureType.TWO_HAND_ZOOM_OUT})
ZOOM_ACTIONS = frozenset({"presentation_zoom_in", "presentation_zoom_out"})
MODE_SHORTCUT_KEYS = frozenset(ord(str(number)) for number in range(1, 8))
QUIT_KEY = ord("q")
CLOSE_KEYS = frozenset({KEY_ESCAPE, QUIT_KEY})
EMERGENCY_KEY = ord("e")
PAUSE_KEY = ord("p")
NEXT_MODE_KEY = ord("m")
CLEAR_CANVAS_KEY = ord("c")
RUNTIME_KEYS = CLOSE_KEYS | MODE_SHORTCUT_KEYS | {EMERGENCY_KEY, PAUSE_KEY, NEXT_MODE_KEY, CLEAR_CANVAS_KEY}
DEFAULT_CAMERA_TIMEOUT_SECONDS = 3.0
MISSING_FRAME_KEY_DELAY_MS = 15


class FrameSource(Protocol):
    def read(self) -> CameraFrame | None: ...


class HandTracker(Protocol):
    def process_frame(self, image: Any) -> HandTrackingResult: ...


class SingleHandRecognizer(Protocol):
    def recognize(self, hand: Any) -> RecognizedGesture: ...


class TwoHandRecognizer(Protocol):
    def recognize(self, hands: tuple[Any, ...]) -> RecognizedGesture | None: ...


class HUD(Protocol):
    def draw(self, frame: Any, result: HandTrackingResult, status: HUDStatus) -> Any: ...


class StepRecorder(Protocol):
    def record(self, timestamp: float, result: HandTrackingResult | None, key: int) -> None: ...


class EventLogger(Protocol):
    enabled: bool

    def log(self, event_type: str, message: str, **data: Any) -> None: ...


class GestureSession:
    """
    Per-frame behaviour of the gesture runtime, without any device access.

    The session turns one tracking result into at most one dispatched action,
    keeps the HUD and logs in step, and makes sure a held mouse button is
    released whenever tracking, the camera or the session itself stops.
    """

    def __init__(
        self,
        mode_manager: ModeManager,
        profile_manager: ProfileManager,
        safety_manager: SafetyManager,
        cooldown_manager: CooldownManager,
        recognizer: SingleHandRecognizer,
        two_hand_recognizer: TwoHandRecognizer,
        hud: HUD,
        mouse_controller: MouseController | Any | None = None,
        system_controller: SystemController | Any | None = None,
        air_canvas: AirCanvas | None = None,
        event_logger: EventLogger | None = None,
        logger: Logger | None = None,
        gesture_confirm_frames: int = 3,
        action_policy: ActionPolicy | None = None,
    ) -> None:
        self.mode_manager = mode_manager
        self.profile_manager = profile_manager
        self.safety_manager = safety_manager
        self.recognizer = recognizer
        self.two_hand_recognizer = two_hand_recognizer
        self.hud = hud
        self.mouse_controller = mouse_controller
        self.system_controller = system_controller
        self.air_canvas = air_canvas
        self.event_logger = event_logger
        self.logger = logger

        self.dispatcher = ActionDispatcher(
            mode_manager=mode_manager,
            profile_manager=profile_manager,
            safety_manager=safety_manager,
            cooldown_manager=cooldown_manager,
            mouse_controller=mouse_controller,
            system_controller=system_controller,
            action_policy=action_policy,
        )

        self.gate = GestureGate(
            confirm_frames=gesture_confirm_frames,
            is_immediate=self._skips_confirmation,
            max_dropout_frames=self.dispatcher.config.hold_release_frames - 1,
        )
        self._last_logged_dispatch: tuple[str, bool, str] | None = None

    def process_frame(self, camera_frame: CameraFrame, result: HandTrackingResult) -> Any:
        """Handle one tracked frame and return the annotated preview image."""
        primary_hand = result.hands[0] if result.has_hands else None
        seen = self._recognize(result.hands, primary_hand)
        gesture = self.gate.update(seen)
        dispatch_result = self.dispatcher.dispatch(
            gesture=gesture,
            hand=primary_hand,
            settled=seen.gesture is gesture.gesture,
        )

        self._log_dispatch_change(gesture, dispatch_result)

        preview = camera_frame.image

        if self.air_canvas is not None:
            self._update_drawing(dispatch_result, primary_hand, result)
            preview = self.air_canvas.overlay(preview)

        status = self._build_status(
            gesture=gesture,
            result=result,
            fps=camera_frame.fps,
            dispatch_result=dispatch_result,
        )

        return self.hud.draw(frame=preview, result=result, status=status)

    def handle_missing_frame(self, first_in_gap: bool) -> None:
        """Stop anything continuous when the camera gives no frame."""
        self.dispatcher.dispatch(gesture=self.gate.update(RecognizedGesture.no_hand()), hand=None)

        if first_in_gap:
            self._warn("Camera returned no frame")

        if self.air_canvas is not None:
            self.air_canvas.lift_pen()

    def handle_key(self, key: int) -> bool:
        """Apply one key press. Returns True when the runtime should close."""
        if key in CLOSE_KEYS:
            return True

        if key == EMERGENCY_KEY:
            self.safety_manager.trigger_emergency_stop()
            self.release_held_input()
            self._log_event("emergency_stop", "Emergency stop triggered from keyboard.")
            self._warn("Emergency stop triggered from keyboard")
        elif key == PAUSE_KEY:
            self._toggle_pause()
        elif key == NEXT_MODE_KEY:
            self._after_mode_change(self.mode_manager.cycle_next(), "Mode changed from keyboard.")
        elif key in MODE_SHORTCUT_KEYS:
            selected_mode = self.mode_manager.set_from_shortcut(chr(key))

            if selected_mode is not None:
                self._after_mode_change(selected_mode, "Mode changed by shortcut.")
        elif key == CLEAR_CANVAS_KEY and self.air_canvas is not None and self.safety_manager.local_actions_allowed:
            self.air_canvas.clear()
            self._log_event("drawing", "Canvas cleared from keyboard.")

        return False

    def release_held_input(self) -> None:
        """Release a held mouse button and lift the drawing pen. Safe to call at any time."""
        if self.mouse_controller is not None and self.mouse_controller.drag_active:
            self.mouse_controller.end_drag()

        if self.air_canvas is not None:
            self.air_canvas.lift_pen()

    def _skips_confirmation(self, gesture: RecognizedGesture) -> bool:
        # Only gestures that pause control react on the first frame. Two-hand
        # zoom events are already measured across two frames, and are let
        # through only when they map to a presentation zoom.
        action = self.dispatcher.action_for(gesture.label)

        if action in PAUSE_ACTIONS:
            return True

        return gesture.gesture in ZOOM_GESTURES and action in ZOOM_ACTIONS

    def _recognize(self, hands: tuple[Any, ...], primary_hand: Any | None) -> RecognizedGesture:
        two_hand_gesture = self.two_hand_recognizer.recognize(hands)

        if two_hand_gesture is not None:
            return two_hand_gesture

        return self.recognizer.recognize(primary_hand)

    def _toggle_pause(self) -> None:
        # After an emergency stop only a restart helps; P must not pretend otherwise.
        if self.safety_manager.emergency_stopped:
            return

        if not self.safety_manager.paused:
            self.safety_manager.pause_control()
            self.release_held_input()
            self._log_event("control_paused", "Control paused from keyboard.")
            self._info("Control paused from keyboard")
            return

        self.safety_manager.resume_control()

        if self.safety_manager.control_enabled:
            self._log_event("control_resumed", "Control resumed from keyboard.")
            self._info("Control resumed from keyboard")
        else:
            message = "Pause ended. Desktop control stays off without permission."
            self._log_event("pause_ended", message)
            self._info(message)

    def _after_mode_change(self, new_mode: Any, message: str) -> None:
        self.release_held_input()
        self.dispatcher.keep_hold_across_mode_change()
        self._log_event("mode_changed", message, mode=new_mode.value)
        self._info(f"Mode changed to {new_mode.value}")

    def _update_drawing(
        self,
        dispatch_result: ActionDispatchResult,
        primary_hand: Any | None,
        result: HandTrackingResult,
    ) -> None:
        assert self.air_canvas is not None

        if dispatch_result.action_name == "clear_canvas" and dispatch_result.executed:
            self._log_event("drawing", self.air_canvas.clear().message, mode=self._mode())
            return

        if dispatch_result.action_name != "draw_air" or not dispatch_result.executed or primary_hand is None:
            self.air_canvas.lift_pen()
            return

        status = self.air_canvas.draw_point(
            landmark=get_landmark(primary_hand.landmarks, 8),
            frame_width=result.frame_width,
            frame_height=result.frame_height,
        )

        if status.message == "Drawing started.":
            self._log_event("drawing", status.message, mode=self._mode())

    def _log_dispatch_change(self, gesture: RecognizedGesture, dispatch_result: ActionDispatchResult) -> None:
        if dispatch_result.action_name == "none":
            self._last_logged_dispatch = None
            return

        # Messages such as "cooling down for 0.31s" or "Scrolled 36." change
        # every frame; compare them with the numbers masked.
        reason = re.sub(r"-?\d+(\.\d+)?", "#", dispatch_result.message)
        signature = (dispatch_result.action_name, dispatch_result.executed, reason)

        if signature == self._last_logged_dispatch:
            return

        self._last_logged_dispatch = signature
        self._log_event(
            "action_dispatch",
            dispatch_result.message,
            gesture=gesture.label,
            action=dispatch_result.action_name,
            executed=dispatch_result.executed,
            mode=self._mode(),
            profile=self.profile_manager.active_profile_name,
        )

    def _build_status(
        self,
        gesture: RecognizedGesture,
        result: HandTrackingResult,
        fps: float,
        dispatch_result: ActionDispatchResult,
    ) -> HUDStatus:
        safety = self.safety_manager
        controller_can_act = any(
            controller is not None and controller.desktop_control_enabled
            for controller in (self.mouse_controller, self.system_controller)
        )

        cursor = dispatch_result.cursor_position
        warning = dispatch_result.message
        pending = self.gate.confirming

        if pending is not None:
            warning = f"Confirming {pending.value}..."

        if safety.emergency_stopped:
            warning = "EMERGENCY STOP ACTIVE. Restart runtime before controlling again."

        primary_hand = result.hands[0] if result.has_hands else None

        return HUDStatus(
            active_mode=self._mode(),
            active_profile=self.profile_manager.active_profile_name,
            tracking_status="Tracking" if result.has_hands else "No hand detected",
            gesture_label=gesture.label,
            gesture_confidence=gesture.confidence,
            action_name=dispatch_result.action_name,
            fps=fps,
            hand_count=result.hand_count,
            handedness=primary_hand.handedness if primary_hand is not None else "none",
            desktop_control_enabled=controller_can_act and safety.control_enabled and not safety.emergency_stopped,
            safe_mode=safety.safe_mode,
            cursor_position=(cursor.x, cursor.y) if cursor is not None else None,
            warning=warning,
            diagnostics_enabled=self.event_logger is not None and self.event_logger.enabled,
            mode_hint=self.profile_manager.active_profile.describe_mode(self._mode()),
        )

    def _mode(self) -> str:
        return str(self.mode_manager.get_mode().value)

    def _log_event(self, event_type: str, message: str, **data: Any) -> None:
        if self.event_logger is not None:
            self.event_logger.log(event_type, message, **data)

    def _info(self, message: str) -> None:
        if self.logger is not None:
            self.logger.info(message)

    def _warn(self, message: str) -> None:
        if self.logger is not None:
            self.logger.warning(message)


def run_session_loop(
    session: GestureSession,
    camera: FrameSource,
    tracker: HandTracker,
    display: Display,
    camera_timeout_seconds: float = DEFAULT_CAMERA_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    recorder: StepRecorder | None = None,
) -> None:
    """
    Run frames through the session until the user closes the window.

    Keys are read on every pass, including passes without a camera frame, so
    E and Q keep working when the camera stalls. If no frame arrives for
    ``camera_timeout_seconds`` the loop raises CameraStreamError. A held mouse
    button is released however the loop ends. A ``recorder`` receives each
    pass's time, tracking result and, if the runtime uses it, the key.
    """
    last_frame_time = clock()
    missing_frame_logged = False

    try:
        while True:
            camera_frame = camera.read()
            result: HandTrackingResult | None = None

            if camera_frame is None:
                session.handle_missing_frame(first_in_gap=not missing_frame_logged)
                missing_frame_logged = True
                now = clock()

                if now - last_frame_time >= camera_timeout_seconds:
                    raise CameraStreamError(
                        f"Camera delivered no frames for {camera_timeout_seconds:.1f}s. "
                        "Check the connection or camera permission."
                    )

                key = display.poll_key(MISSING_FRAME_KEY_DELAY_MS)
            else:
                missing_frame_logged = False
                result = tracker.process_frame(camera_frame.image)
                # Read after tracking, just before the session's cooldowns read
                # the clock, so a replay of this time makes the same decisions.
                now = last_frame_time = clock()
                display.show(session.process_frame(camera_frame, result))
                key = display.poll_key(1)

            if recorder is not None:
                # Any other key is left out, so a recording never holds typed text.
                recorder.record(now, result, key if key in RUNTIME_KEYS else NO_KEY)

            if key != NO_KEY and session.handle_key(key):
                break
    finally:
        session.release_held_input()


def run_gesture_runtime(
    camera_config: CameraStreamConfig,
    tracker_config: HandTrackerConfig,
    mode_manager: ModeManager,
    profile_manager: ProfileManager,
    safety_manager: SafetyManager,
    cooldown_manager: CooldownManager,
    recognizer: SingleHandRecognizer,
    two_hand_recognizer: TwoHandRecognizer,
    hud: HUD,
    mouse_controller: MouseController | None = None,
    system_controller: SystemController | None = None,
    air_canvas: AirCanvas | None = None,
    event_logger: DiagnosticEventLogger | None = None,
    logger: Logger | None = None,
    gesture_confirm_frames: int = 3,
    camera_timeout_seconds: float = DEFAULT_CAMERA_TIMEOUT_SECONDS,
    action_policy: ActionPolicy | None = None,
    recorder: StepRecorder | None = None,
) -> None:
    display = OpenCVDisplay(WINDOW_TITLE)

    session = GestureSession(
        mode_manager=mode_manager,
        profile_manager=profile_manager,
        safety_manager=safety_manager,
        cooldown_manager=cooldown_manager,
        recognizer=recognizer,
        two_hand_recognizer=two_hand_recognizer,
        hud=hud,
        mouse_controller=mouse_controller,
        system_controller=system_controller,
        air_canvas=air_canvas,
        event_logger=event_logger,
        logger=logger,
        gesture_confirm_frames=gesture_confirm_frames,
        action_policy=action_policy,
    )

    if event_logger:
        event_logger.log(
            "runtime_started",
            "Gesture runtime started.",
            profile=profile_manager.active_profile_name,
            mode=mode_manager.get_mode().value,
        )

    try:
        with CameraStream(config=camera_config, logger=logger) as camera, MediaPipeHandTracker(
            config=tracker_config, logger=logger
        ) as tracker:
            run_session_loop(
                session,
                camera,
                tracker,
                display,
                camera_timeout_seconds=camera_timeout_seconds,
                recorder=recorder,
            )
    finally:
        session.release_held_input()

        if event_logger:
            event_logger.log("runtime_closed", "Gesture runtime closed.")
