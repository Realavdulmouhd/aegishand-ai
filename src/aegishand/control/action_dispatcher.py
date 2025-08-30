from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil
from typing import Any, Protocol

from aegishand.control.actions import (
    LOCAL_ACTIONS,
    MOUSE_ACTIONS,
    NO_ACTION,
    ONCE_PER_HOLD_ACTIONS,
    PAUSE_ACTIONS,
    SECURITY_STATE_ACTIONS,
    SYSTEM_ACTIONS,
    action_for_gesture,
    normalize_action,
)
from aegishand.control.dwell_click import DwellClicker
from aegishand.control.mouse_controller import CursorPosition
from aegishand.control.system_controller import SystemActionResult
from aegishand.gestures.gesture_types import GestureType, RecognizedGesture
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import STOP_GESTURE_DEFAULTS, DwellClickSettings, ProfileManager
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.vision.landmark_utils import NormalizedLandmark

WRIST = 0
INDEX_TIP = 8
TWO_HAND_GESTURES = frozenset({"two_hand_lock", "two_hand_zoom_in", "two_hand_zoom_out"})



class HandLike(Protocol):
    @property
    def handedness(self) -> str: ...

    @property
    def confidence(self) -> float: ...

    @property
    def landmarks(self) -> Sequence[NormalizedLandmark]: ...


class MouseControlPort(Protocol):
    desktop_control_enabled: bool
    drag_active: bool

    def preview_target(self, normalized_x: float, normalized_y: float) -> CursorPosition: ...

    def move_to(self, normalized_x: float, normalized_y: float) -> CursorPosition: ...

    def left_click(self) -> bool: ...

    def right_click(self) -> bool: ...

    def start_drag(self) -> bool: ...

    def update_drag(self, normalized_x: float, normalized_y: float) -> CursorPosition: ...

    def end_drag(self) -> bool: ...

    def scroll(self, amount: int) -> bool: ...


@dataclass(frozen=True)
class ActionDispatcherConfig:
    min_action_confidence: float = 0.70

    click_cooldown_seconds: float = 0.55
    right_click_cooldown_seconds: float = 0.70
    scroll_cooldown_seconds: float = 0.08

    system_action_cooldown_seconds: float = 0.55
    brightness_cooldown_seconds: float = 0.85
    presentation_cooldown_seconds: float = 0.65
    two_hand_cooldown_seconds: float = 0.85
    security_action_cooldown_seconds: float = 0.90

    scroll_deadzone: float = 0.025
    scroll_sensitivity: int = 900
    min_scroll_step: int = 4

    # Frames without a hand before a held gesture counts as released. A drag
    # is released on the first such frame; this only decides when a
    # once-per-hold action may fire again.
    hold_release_frames: int = 3


@dataclass(frozen=True)
class ActionDispatchResult:
    action_name: str
    executed: bool
    message: str
    cursor_position: CursorPosition | None = None
    preview_only: bool = False
    cooling_down: bool = False


class ActionDispatcher:
    """
    Decides what a recognized gesture does and runs it if every check passes.

    Order of checks for a gesture: profile mapping for the active mode, gesture
    confidence, once-per-hold rule, then the safety manager (emergency stop,
    permission, safe mode) and the action's cooldown. Pause gestures skip the
    checks because they only ever reduce control.
    """

    def __init__(
        self,
        mode_manager: ModeManager,
        safety_manager: SafetyManager,
        cooldown_manager: CooldownManager,
        profile_manager: ProfileManager | None = None,
        mouse_controller: MouseControlPort | None = None,
        system_controller: Any | None = None,
        config: ActionDispatcherConfig | None = None,
        action_policy: ActionPolicy | None = None,
        logger: Any | None = None,
    ) -> None:
        self.mode_manager = mode_manager
        self.profile_manager = profile_manager
        self.safety_manager = safety_manager
        self.cooldown_manager = cooldown_manager
        self.mouse = mouse_controller
        self.system = system_controller
        self.config = config or ActionDispatcherConfig()
        self.action_policy = action_policy or ActionPolicy.empty()
        self.logger = logger

        self._last_scroll_y: float | None = None
        self._held: tuple[str, str] | None = None
        self._frames_without_hand = 0
        self._dwell = DwellClicker()
        self._dwell_fed = False
        self._settled = True
        self._frames_without_dwell = 0

    def dispatch(
        self,
        gesture: RecognizedGesture | None,
        hand: HandLike | None,
        settled: bool = True,
    ) -> ActionDispatchResult:
        """
        Handle one frame's gesture. ``None`` means no usable gesture this frame.

        ``settled`` is False while the hand already shows something else and
        the gate is still holding on to the old gesture; the cursor keeps
        following, but the frame does not count towards a dwell click.
        """
        self._dwell_fed = False
        self._settled = settled
        result = self._dispatch(gesture, hand)

        # Only frames that really moved the cursor count as resting, so a
        # pause, a lost hand or any other gesture starts the dwell wait again.
        # A spot that clicked stays used up across a short gap, so one bad
        # frame cannot click it twice, but a longer gap frees it.
        if self._dwell_fed:
            self._frames_without_dwell = 0
        else:
            self._frames_without_dwell += 1
            self._dwell.reset(forget_click=self._frames_without_dwell >= self.config.hold_release_frames)

        return result

    def _dispatch(
        self,
        gesture: RecognizedGesture | None,
        hand: HandLike | None,
    ) -> ActionDispatchResult:
        if gesture is None:
            self._note_missing_hand()
            return self._result("none", False, "No gesture detected.", preview_only=True)

        gesture_label = gesture.label

        # A "no hand" gesture counts as hand loss even if a hand object is
        # passed, e.g. while the gate is still confirming a returning hand.
        if gesture.gesture is GestureType.NO_HAND or (hand is None and gesture_label not in TWO_HAND_GESTURES):
            self._note_missing_hand()
            return self._result("none", False, "No hand detected.", preview_only=True)

        self._frames_without_hand = 0
        active_mode = self._active_mode()
        action_name = self._resolve_action(active_mode, gesture_label)
        hold = (active_mode, gesture_label)

        if action_name in NO_ACTION:
            self._held = hold
            self._end_drag_if_needed()
            return self._result(
                "none",
                False,
                f"No profile mapping for gesture '{gesture_label}' in mode '{active_mode}'.",
                preview_only=True,
            )

        if action_name in PAUSE_ACTIONS:
            self._held = hold
            self._end_drag_if_needed()
            self.safety_manager.pause_control()
            message = (
                "Two-hand lock detected. Control paused safely."
                if action_name == "emergency_pause"
                else "Control paused by gesture."
            )
            return self._result(action_name, True, message)

        if gesture.confidence < self.config.min_action_confidence:
            # A weak frame of a different gesture ends the current hold, but
            # does not start a new one; a weak frame of the same gesture
            # changes nothing.
            if hold != self._held:
                self._held = None

            self._end_drag_if_needed()
            return self._result(action_name, False, "Gesture confidence is too low for action.", preview_only=True)

        is_new_hold = hold != self._held
        self._held = hold

        if action_name in ONCE_PER_HOLD_ACTIONS and not is_new_hold:
            return self._result(
                action_name,
                False,
                f"{action_name} already handled. Change gesture to repeat it.",
                preview_only=True,
            )

        return self._execute_action(action_name, hand)

    def keep_hold_across_mode_change(self) -> None:
        """Treat the gesture held now as already handled in the new mode."""
        if self._held is not None:
            self._held = (self._active_mode(), self._held[1])

    def action_for(self, gesture_label: str) -> str:
        """The action this gesture maps to in the current mode, without running it."""
        return self._resolve_action(self._active_mode(), gesture_label)

    def dispatch_action(
        self,
        action_name: str,
        hand: HandLike | None = None,
        confidence: float = 1.0,
        is_dangerous: bool = False,
    ) -> ActionDispatchResult:
        """Run a named action directly, with the same safety checks as a gesture."""
        self._dwell.reset()
        action_name = normalize_action(action_name)

        if confidence < self.config.min_action_confidence:
            self._end_drag_if_needed()
            return self._result(action_name, False, "Action confidence is too low.", preview_only=True)

        if action_name in PAUSE_ACTIONS:
            self._end_drag_if_needed()
            self.safety_manager.pause_control()
            return self._result(action_name, True, "Control paused safely.")

        if action_name in NO_ACTION:
            self._end_drag_if_needed()
            return self._result("none", False, "No action is mapped.", preview_only=True)

        if not self._can_execute(action_name, is_dangerous=is_dangerous):
            return self._blocked(action_name)

        return self._execute_action(action_name, hand)

    def _execute_action(self, action_name: str, hand: HandLike | None) -> ActionDispatchResult:
        if action_name in MOUSE_ACTIONS:
            if hand is None:
                return self._result(action_name, False, "Mouse action needs a primary hand.", preview_only=True)

            return self._execute_mouse_action(action_name, hand)

        self._end_drag_if_needed()

        if action_name in SYSTEM_ACTIONS:
            return self._execute_system_action(action_name)

        if action_name in SECURITY_STATE_ACTIONS:
            return self._execute_safety_action(action_name)

        if action_name in LOCAL_ACTIONS:
            if not self.safety_manager.local_actions_allowed:
                reason = "emergency stop is active" if self.safety_manager.emergency_stopped else "control is paused"
                return self._result(action_name, False, f"Blocked '{action_name}' because {reason}.", preview_only=True)

            return self._result(action_name, True, f"Local action '{action_name}' ready.", preview_only=True)

        return self._result(
            action_name,
            False,
            f"Action '{action_name}' is configured but not implemented yet.",
            preview_only=True,
        )

    def _execute_mouse_action(self, action_name: str, hand: HandLike) -> ActionDispatchResult:
        mouse = self.mouse

        if mouse is None:
            return self._result(
                action_name,
                False,
                f"{action_name} previewed only. Mouse controller is not connected.",
                preview_only=True,
            )

        if action_name == "end_drag":
            return self._end_drag(mouse)

        if action_name in {"scroll", "scroll_up", "scroll_down"}:
            self._end_drag_if_needed()
            return self._scroll(mouse, hand, action_name)

        index_tip = self._landmark(hand, INDEX_TIP)

        if index_tip is None:
            return self._result(action_name, False, "Index fingertip landmark was not found.", preview_only=True)

        if action_name == "move_cursor":
            self._end_drag_if_needed()
            return self._move_cursor(mouse, index_tip)

        if action_name in {"left_click", "right_click"}:
            self._end_drag_if_needed()
            return self._click(mouse, index_tip, action_name)

        if action_name in {"drag", "update_drag"}:
            return self._drag(mouse, index_tip, start=action_name == "drag")

        return self._result(action_name, False, f"Mouse action '{action_name}' is not handled.", preview_only=True)

    def _execute_safety_action(self, action_name: str) -> ActionDispatchResult:
        cooldown = self.config.security_action_cooldown_seconds

        if not self.cooldown_manager.use_if_ready(action_name, cooldown_seconds=cooldown):
            return self._cooling_down(action_name, cooldown)

        if action_name == "security_pause":
            self.safety_manager.pause_control()
            return self._result(action_name, True, "Security pause executed. Control is paused safely.")

        self.safety_manager.resume_control()
        resumed = self.safety_manager.control_enabled

        if resumed:
            message = "Security resume executed. Control is enabled again."
        elif self.safety_manager.emergency_stopped:
            message = "Security resume was blocked by the emergency stop."
        else:
            message = "Pause ended. Desktop control stays off without permission."

        return self._result(action_name, resumed, message, preview_only=not resumed)

    def _execute_system_action(self, action_name: str) -> ActionDispatchResult:
        if self.system is None:
            return self._result(
                action_name,
                False,
                f"{action_name} previewed only. System controller is not connected.",
                preview_only=True,
            )

        if not self._can_execute(action_name):
            return self._blocked(action_name)

        cooldown = self._cooldown_for_action(action_name)

        if not self.cooldown_manager.use_if_ready(action_name, cooldown_seconds=cooldown):
            return self._cooling_down(action_name, cooldown)

        system_action = getattr(self.system, action_name, None)

        if not callable(system_action):
            return self._result(
                action_name,
                False,
                f"System controller does not support '{action_name}'.",
                preview_only=True,
            )

        result: SystemActionResult = system_action()

        return self._result(action_name, result.executed, result.message, preview_only=not result.executed)

    def _move_cursor(self, mouse: MouseControlPort, index_tip: NormalizedLandmark) -> ActionDispatchResult:
        if not self._can_execute("move_cursor"):
            return self._result(
                "move_cursor_preview",
                False,
                self.safety_manager.last_block_reason,
                cursor_position=mouse.preview_target(index_tip.x, index_tip.y),
                preview_only=True,
            )

        cursor_position = mouse.move_to(index_tip.x, index_tip.y)
        executed = mouse.desktop_control_enabled
        message = "Cursor moved." if executed else "Cursor target previewed."
        dwell = self._dwell_settings()

        if executed and dwell is not None and self._settled:
            self._dwell_fed = True
            now = self.cooldown_manager.clock()

            if self._dwell.update(cursor_position, now, dwell):
                result = self._click(mouse, index_tip, "left_click", cursor_position)

                if result.cooling_down:
                    self._dwell.retry()

                return result

            remaining = self._dwell.remaining_seconds(now, dwell)

            # Shown only once the cursor has stayed put for a frame, so a moving
            # cursor does not flash a countdown.
            if self._dwell.waiting_to_leave:
                message = "Cursor moved. Move away to click again."
            elif remaining is not None and remaining < dwell.seconds:
                # Rounded up, so the countdown never shows 0.0 before the click.
                tenths = ceil(round(remaining * 10, 6))
                message = f"Cursor resting. Dwell click in {tenths / 10:.1f}s."

        return self._result(
            "move_cursor",
            executed,
            message,
            cursor_position=cursor_position,
            preview_only=not executed,
        )

    def _dwell_settings(self) -> DwellClickSettings | None:
        if self.profile_manager is None:
            return None

        return self.profile_manager.active_profile.dwell_click

    def _click(
        self,
        mouse: MouseControlPort,
        index_tip: NormalizedLandmark,
        action_name: str,
        cursor_position: CursorPosition | None = None,
    ) -> ActionDispatchResult:
        # A dwell click passes the position it just moved to; asking the
        # controller again would step its smoothing a second time.
        if cursor_position is None:
            cursor_position = mouse.preview_target(index_tip.x, index_tip.y)

        if not self._can_execute(action_name):
            return self._blocked(action_name, cursor_position)

        cooldown = (
            self.config.click_cooldown_seconds
            if action_name == "left_click"
            else self.config.right_click_cooldown_seconds
        )

        if not self.cooldown_manager.use_if_ready(action_name, cooldown_seconds=cooldown):
            return self._cooling_down(action_name, cooldown, cursor_position)

        executed = mouse.left_click() if action_name == "left_click" else mouse.right_click()

        return self._result(
            action_name,
            executed,
            f"{action_name} executed." if executed else f"{action_name} previewed only.",
            cursor_position=cursor_position,
            preview_only=not executed,
        )

    def _drag(self, mouse: MouseControlPort, index_tip: NormalizedLandmark, start: bool) -> ActionDispatchResult:
        name = "drag" if start else "update_drag"

        if not self._can_execute(name, is_dangerous=self.action_policy.is_high_risk("drag")):
            self._end_drag_if_needed()
            return self._result(
                "drag_preview",
                False,
                self.safety_manager.last_block_reason,
                cursor_position=mouse.preview_target(index_tip.x, index_tip.y),
                preview_only=True,
            )

        started = mouse.start_drag() if start else False
        cursor_position = mouse.update_drag(index_tip.x, index_tip.y)
        executed = mouse.desktop_control_enabled

        return self._result(
            "drag" if start else "update_drag",
            executed,
            "Drag started." if started else "Dragging.",
            cursor_position=cursor_position,
            preview_only=not executed,
        )

    def _end_drag(self, mouse: MouseControlPort) -> ActionDispatchResult:
        was_active = mouse.drag_active
        executed = mouse.end_drag()

        return self._result(
            "end_drag",
            executed,
            "Drag ended." if was_active else "Drag was not active.",
            preview_only=not executed,
        )

    def _scroll(self, mouse: MouseControlPort, hand: HandLike, action_name: str) -> ActionDispatchResult:
        wrist = self._landmark(hand, WRIST)

        if wrist is None:
            return self._result("scroll", False, "Wrist landmark was not found.", preview_only=True)

        if self._last_scroll_y is None:
            self._last_scroll_y = wrist.y
            return self._result(
                "scroll_ready",
                False,
                "Scroll reference locked. Move palm up or down.",
                preview_only=True,
            )

        step = abs(self.config.scroll_sensitivity // 25)

        if action_name == "scroll_up":
            scroll_amount = step
        elif action_name == "scroll_down":
            scroll_amount = -step
        else:
            delta_y = wrist.y - self._last_scroll_y
            self._last_scroll_y = wrist.y

            if abs(delta_y) < self.config.scroll_deadzone:
                return self._result(
                    "scroll",
                    False,
                    "Palm movement is inside scroll dead zone.",
                    preview_only=True,
                )

            scroll_amount = int(-delta_y * self.config.scroll_sensitivity)

            if scroll_amount == 0:
                scroll_amount = -self.config.min_scroll_step if delta_y > 0 else self.config.min_scroll_step

        if not self._can_execute(action_name, is_dangerous=self.action_policy.is_high_risk("scroll")):
            return self._blocked(action_name)

        if not self.cooldown_manager.use_if_ready("scroll", cooldown_seconds=self.config.scroll_cooldown_seconds):
            return self._result("scroll", False, "Scroll cooldown active.", preview_only=True)

        executed = mouse.scroll(scroll_amount)

        return self._result(
            "scroll",
            executed,
            f"Scrolled {scroll_amount}." if executed else f"Scroll preview: {scroll_amount}.",
            preview_only=not executed,
        )

    def _resolve_action(self, active_mode: str, gesture_label: str) -> str:
        if self.profile_manager is None:
            return normalize_action(STOP_GESTURE_DEFAULTS.get(gesture_label))

        return action_for_gesture(self.profile_manager, active_mode, gesture_label)

    def _active_mode(self) -> str:
        return str(self.mode_manager.get_mode().value).strip().lower()

    @staticmethod
    def _landmark(hand: HandLike, index: int) -> NormalizedLandmark | None:
        landmarks = hand.landmarks
        return landmarks[index] if 0 <= index < len(landmarks) else None

    def _cooldown_for_action(self, action_name: str) -> float:
        if action_name in {"brightness_up", "brightness_down"}:
            return self.config.brightness_cooldown_seconds

        if action_name in {"presentation_zoom_in", "presentation_zoom_out"}:
            return self.config.two_hand_cooldown_seconds

        if action_name.startswith("presentation_"):
            return self.config.presentation_cooldown_seconds

        if action_name.startswith("security_"):
            return self.config.security_action_cooldown_seconds

        return self.config.system_action_cooldown_seconds

    def _can_execute(self, action_name: str, is_dangerous: bool = False) -> bool:
        is_dangerous = is_dangerous or self.action_policy.is_high_risk(action_name)
        return self.safety_manager.can_execute_action(action_name, is_dangerous=is_dangerous)

    def _blocked(self, action_name: str, cursor_position: CursorPosition | None = None) -> ActionDispatchResult:
        return self._result(
            action_name,
            False,
            self.safety_manager.last_block_reason,
            cursor_position=cursor_position,
            preview_only=True,
        )

    def _cooling_down(
        self,
        action_name: str,
        cooldown_seconds: float,
        cursor_position: CursorPosition | None = None,
    ) -> ActionDispatchResult:
        remaining = self.cooldown_manager.remaining_seconds(action_name, cooldown_seconds=cooldown_seconds)

        return self._result(
            action_name,
            False,
            f"{action_name} is cooling down for {remaining:.2f}s.",
            cursor_position=cursor_position,
            preview_only=True,
            cooling_down=True,
        )

    def _note_missing_hand(self) -> None:
        self._end_drag_if_needed()
        self._last_scroll_y = None
        self._frames_without_hand += 1

        if self._frames_without_hand >= self.config.hold_release_frames:
            self._held = None

    def _end_drag_if_needed(self) -> None:
        if self.mouse is not None and self.mouse.drag_active:
            self.mouse.end_drag()

    def _result(
        self,
        action_name: str,
        executed: bool,
        message: str,
        cursor_position: CursorPosition | None = None,
        preview_only: bool = False,
        cooling_down: bool = False,
    ) -> ActionDispatchResult:
        result = ActionDispatchResult(
            action_name=action_name,
            executed=executed,
            message=message,
            cursor_position=cursor_position,
            preview_only=preview_only,
            cooling_down=cooling_down,
        )

        if self.logger is not None:
            verb = "dispatched" if result.executed else "blocked or previewed"
            self.logger.info("Action %s: %s | %s", verb, result.action_name, result.message)

        return result
