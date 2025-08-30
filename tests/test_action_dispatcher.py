from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from aegishand.control.action_dispatcher import ActionDispatcher, ActionDispatcherConfig
from aegishand.control.mouse_controller import CursorPosition
from aegishand.control.system_controller import SystemActionResult
from aegishand.gestures.gesture_types import GestureType, RecognizedGesture
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.vision.landmark_utils import NormalizedLandmark


@dataclass(frozen=True)
class FakeHand:
    handedness: str
    confidence: float
    landmarks: tuple[NormalizedLandmark, ...]


class FakeMouse:
    def __init__(self) -> None:
        self.desktop_control_enabled = True
        self.drag_active = False
        self.left_clicks = 0
        self.right_clicks = 0
        self.scroll_amounts: list[int] = []
        self.last_position: CursorPosition | None = None

    def preview_target(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        self.last_position = CursorPosition(x=int(normalized_x * 1000), y=int(normalized_y * 1000))
        return self.last_position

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
        return True

    def update_drag(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        return self.preview_target(normalized_x, normalized_y)

    def end_drag(self) -> bool:
        if not self.drag_active:
            return False
        self.drag_active = False
        return True

    def scroll(self, amount: int) -> bool:
        self.scroll_amounts.append(amount)
        return True

    def reset_smoothing(self) -> None:
        self.last_position = None


class FakeSystem:
    def __init__(self) -> None:
        self.desktop_control_enabled = True
        self.calls: list[str] = []

    def play_pause(self) -> SystemActionResult:
        self.calls.append("play_pause")
        return SystemActionResult(True, "Play or pause executed.")

    def next_track(self) -> SystemActionResult:
        self.calls.append("next_track")
        return SystemActionResult(True, "Next track executed.")

    def previous_track(self) -> SystemActionResult:
        self.calls.append("previous_track")
        return SystemActionResult(True, "Previous track executed.")

    def mute(self) -> SystemActionResult:
        self.calls.append("mute")
        return SystemActionResult(True, "Mute executed.")

    def volume_up(self) -> SystemActionResult:
        self.calls.append("volume_up")
        return SystemActionResult(True, "Volume up executed.")

    def volume_down(self) -> SystemActionResult:
        self.calls.append("volume_down")
        return SystemActionResult(True, "Volume down executed.")

    def brightness_up(self) -> SystemActionResult:
        self.calls.append("brightness_up")
        return SystemActionResult(True, "Brightness up executed.")

    def brightness_down(self) -> SystemActionResult:
        self.calls.append("brightness_down")
        return SystemActionResult(True, "Brightness down executed.")

    def presentation_start(self) -> SystemActionResult:
        self.calls.append("presentation_start")
        return SystemActionResult(True, "Presentation start executed.")

    def presentation_next(self) -> SystemActionResult:
        self.calls.append("presentation_next")
        return SystemActionResult(True, "Next slide executed.")

    def presentation_previous(self) -> SystemActionResult:
        self.calls.append("presentation_previous")
        return SystemActionResult(True, "Previous slide executed.")

    def presentation_blank(self) -> SystemActionResult:
        self.calls.append("presentation_blank")
        return SystemActionResult(True, "Blank screen executed.")

    def presentation_unblank(self) -> SystemActionResult:
        self.calls.append("presentation_unblank")
        return SystemActionResult(True, "Unblank screen executed.")

    def presentation_zoom_in(self) -> SystemActionResult:
        self.calls.append("presentation_zoom_in")
        return SystemActionResult(True, "Zoom in executed.")

    def presentation_zoom_out(self) -> SystemActionResult:
        self.calls.append("presentation_zoom_out")
        return SystemActionResult(True, "Zoom out executed.")


def make_hand(wrist_y: float = 0.50, index_x: float = 0.40) -> FakeHand:
    landmarks = [NormalizedLandmark(index=i, x=0.5, y=0.5, z=0.0) for i in range(21)]
    landmarks[0] = NormalizedLandmark(index=0, x=0.5, y=wrist_y, z=0.0)
    landmarks[8] = NormalizedLandmark(index=8, x=index_x, y=0.30, z=0.0)

    return FakeHand(handedness="Right", confidence=0.95, landmarks=tuple(landmarks))


def make_dispatcher() -> tuple[ActionDispatcher, FakeMouse, FakeSystem, SafetyManager, ModeManager]:
    safety = SafetyManager(safe_mode=True, require_permission=True, control_enabled=True)
    mode_manager = ModeManager()
    profile_manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="default")

    mouse = FakeMouse()
    system = FakeSystem()

    dispatcher = ActionDispatcher(
        mode_manager=mode_manager,
        profile_manager=profile_manager,
        safety_manager=safety,
        cooldown_manager=CooldownManager(default_seconds=0.1),
        mouse_controller=mouse,
        system_controller=system,
        config=ActionDispatcherConfig(
            click_cooldown_seconds=0.1,
            right_click_cooldown_seconds=0.1,
            scroll_cooldown_seconds=0.0,
            system_action_cooldown_seconds=0.0,
            brightness_cooldown_seconds=0.0,
            presentation_cooldown_seconds=0.0,
            two_hand_cooldown_seconds=0.0,
        ),
    )

    return dispatcher, mouse, system, safety, mode_manager


def test_index_point_moves_cursor() -> None:
    dispatcher, mouse, _, _, _ = make_dispatcher()

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90),
        hand=make_hand(),
    )

    assert result.action_name == "move_cursor"
    assert result.cursor_position == CursorPosition(x=400, y=300)
    assert mouse.last_position == CursorPosition(x=400, y=300)


def test_presentation_next_slide() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90),
        hand=make_hand(),
    )

    assert result.action_name == "presentation_next"
    assert system.calls == ["presentation_next"]


def test_drawing_action_is_local() -> None:
    dispatcher, _, _, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("drawing")

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90),
        hand=make_hand(),
    )

    assert result.action_name == "draw_air"
    assert result.executed is True


def test_two_hand_lock_pauses_control() -> None:
    dispatcher, _, _, safety, mode_manager = make_dispatcher()
    mode_manager.set_mode("mouse")

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.TWO_HAND_LOCK, confidence=0.95),
        hand=None,
    )

    assert result.action_name == "emergency_pause"
    assert safety.control_enabled is False


def test_two_hand_zoom_in_controls_presentation() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.TWO_HAND_ZOOM_IN, confidence=0.90),
        hand=None,
    )

    assert result.action_name == "presentation_zoom_in"
    assert system.calls == ["presentation_zoom_in"]


def test_peace_in_drawing_mode_does_not_click_desktop() -> None:
    dispatcher, mouse, _, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("drawing")

    result = dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90),
        hand=make_hand(),
    )

    assert result.action_name == "none"
    assert mouse.left_clicks == 0


def test_pinch_in_drawing_mode_does_not_start_drag() -> None:
    dispatcher, mouse, _, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("drawing")

    dispatcher.dispatch(
        gesture=RecognizedGesture(GestureType.PINCH, confidence=0.91),
        hand=make_hand(),
    )

    assert mouse.drag_active is False


def test_held_peace_clicks_once() -> None:
    from dataclasses import replace

    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.config = replace(dispatcher.config, click_cooldown_seconds=0.0)

    for _ in range(5):
        dispatcher.dispatch(
            gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90),
            hand=make_hand(),
        )

    assert mouse.left_clicks == 1


def test_peace_clicks_again_after_release() -> None:
    from dataclasses import replace

    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.config = replace(dispatcher.config, click_cooldown_seconds=0.0)
    peace = RecognizedGesture(GestureType.PEACE, confidence=0.90)

    dispatcher.dispatch(gesture=peace, hand=make_hand())
    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90), hand=make_hand())
    dispatcher.dispatch(gesture=peace, hand=make_hand())

    assert mouse.left_clicks == 2


def test_held_presentation_gesture_advances_one_slide() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    for _ in range(4):
        dispatcher.dispatch(
            gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90),
            hand=make_hand(),
        )

    assert system.calls == ["presentation_next"]


def test_held_volume_gesture_keeps_repeating() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("volume")

    for _ in range(3):
        dispatcher.dispatch(
            gesture=RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90),
            hand=make_hand(),
        )

    assert system.calls == ["volume_up", "volume_up", "volume_up"]


def test_low_confidence_first_frame_does_not_use_up_the_hold() -> None:
    dispatcher, mouse, _, _, _ = make_dispatcher()

    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PEACE, confidence=0.30), hand=make_hand())
    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90), hand=make_hand())

    assert mouse.left_clicks == 1


def _dispatcher_with_policy(safe_mode: bool):
    from aegishand.safety.action_policy import ActionPolicy

    dispatcher, mouse, _, safety, _ = make_dispatcher()
    safety.safe_mode = safe_mode
    dispatcher.action_policy = ActionPolicy({"left_click": "high"})
    return dispatcher, mouse


def test_safe_mode_blocks_high_risk_action() -> None:
    dispatcher, mouse = _dispatcher_with_policy(safe_mode=True)

    result = dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90), hand=make_hand())

    assert mouse.left_clicks == 0
    assert "safe mode" in result.message.lower()


def test_high_risk_action_runs_when_safe_mode_is_off() -> None:
    dispatcher, mouse = _dispatcher_with_policy(safe_mode=False)

    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90), hand=make_hand())

    assert mouse.left_clicks == 1


def _press(dispatcher, gesture: GestureType, confidence: float = 0.90, hand=None) -> None:
    dispatcher.dispatch(
        gesture=RecognizedGesture(gesture, confidence=confidence),
        hand=make_hand() if hand is None else hand,
    )


def test_unmapped_gesture_between_holds_rearms_the_action() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    _press(dispatcher, GestureType.INDEX_POINT)
    _press(dispatcher, GestureType.UNKNOWN, confidence=0.20)
    _press(dispatcher, GestureType.INDEX_POINT)

    assert system.calls == ["presentation_next", "presentation_next"]


def test_unmapped_gesture_in_media_mode_rearms_the_action() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("media")

    _press(dispatcher, GestureType.PEACE)
    _press(dispatcher, GestureType.INDEX_POINT)  # not mapped in default/media
    _press(dispatcher, GestureType.PEACE)

    assert system.calls == ["next_track", "next_track"]


def test_one_frame_without_a_hand_does_not_rearm_the_hold() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    _press(dispatcher, GestureType.INDEX_POINT)
    dispatcher.dispatch(gesture=RecognizedGesture.no_hand(), hand=None)
    _press(dispatcher, GestureType.INDEX_POINT)

    assert system.calls == ["presentation_next"]


def test_hand_missing_for_several_frames_rearms_the_hold() -> None:
    dispatcher, _, system, _, mode_manager = make_dispatcher()
    mode_manager.set_mode("presentation")

    _press(dispatcher, GestureType.INDEX_POINT)
    for _ in range(dispatcher.config.hold_release_frames):
        dispatcher.dispatch(gesture=RecognizedGesture.no_hand(), hand=None)
    _press(dispatcher, GestureType.INDEX_POINT)

    assert system.calls == ["presentation_next", "presentation_next"]


def test_hand_loss_still_releases_drag_at_once() -> None:
    dispatcher, mouse, _, _, _ = make_dispatcher()

    _press(dispatcher, GestureType.PINCH)
    dispatcher.dispatch(gesture=RecognizedGesture.no_hand(), hand=None)

    assert mouse.drag_active is False


def test_click_blocked_by_cooldown_uses_up_the_hold() -> None:
    from dataclasses import replace

    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.config = replace(dispatcher.config, click_cooldown_seconds=60.0)
    dispatcher.cooldown_manager.mark_used("left_click")

    _press(dispatcher, GestureType.PEACE)
    dispatcher.cooldown_manager.reset("left_click")
    _press(dispatcher, GestureType.PEACE)

    assert mouse.left_clicks == 0


def test_stop_gesture_mapped_to_no_action_still_pauses(tmp_path) -> None:
    profile_path = tmp_path / "gestures.yaml"
    profile_path.write_text(
        "profiles:\n  default:\n    default_mode: mouse\n    modes:\n      mouse:\n"
        '        fist: "no_action"\n        two_hand_lock: ""\n      media:\n        fist: ~\n'
        "        two_hand_lock: none\n      volume:\n        fist:\n",
        encoding="utf-8",
    )
    dispatcher, _, _, safety, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path=profile_path, active_profile="default")

    _press(dispatcher, GestureType.FIST)
    assert safety.control_enabled is False

    safety.resume_control()
    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.TWO_HAND_LOCK, confidence=0.95), hand=None)
    assert safety.control_enabled is False

    for mode in ("media", "volume"):
        dispatcher.mode_manager.set_mode(mode)
        safety.resume_control()
        _press(dispatcher, GestureType.FIST)
        assert safety.control_enabled is False, mode

    dispatcher.mode_manager.set_mode("media")
    safety.resume_control()
    dispatcher.dispatch(gesture=RecognizedGesture(GestureType.TWO_HAND_LOCK, confidence=0.95), hand=None)
    assert safety.control_enabled is False


def test_safe_mode_checks_scroll_and_drag_variants_on_the_gesture_path(tmp_path) -> None:
    from aegishand.safety.action_policy import ActionPolicy

    profile_path = tmp_path / "gestures.yaml"
    profile_path.write_text(
        "profiles:\n  default:\n    default_mode: mouse\n    modes:\n      mouse:\n"
        '        open_palm: "scroll_up"\n        pinch: "update_drag"\n',
        encoding="utf-8",
    )
    dispatcher, mouse, _, safety, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path=profile_path, active_profile="default")
    safety.safe_mode = True
    dispatcher.action_policy = ActionPolicy({"update_drag": "high", "scroll_up": "high"})

    for _ in range(2):
        _press(dispatcher, GestureType.OPEN_PALM)
    drag = dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PINCH, confidence=0.9), hand=make_hand())

    assert mouse.scroll_amounts == []
    assert drag.executed is False


def test_project_policy_blocks_the_workstation_lock_in_safe_mode() -> None:
    from aegishand.safety.action_policy import ActionPolicy

    dispatcher, _, system, _, _ = make_dispatcher()
    dispatcher.action_policy = ActionPolicy.from_yaml("config/action_policies.yaml")

    result = dispatcher.dispatch_action("security_lock")

    assert system.calls == []
    assert "safe mode" in result.message.lower()


def test_dwell_click_counts_down_then_clicks_once() -> None:
    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="accessibility")
    clock = [0.0]
    dispatcher.cooldown_manager = CooldownManager(default_seconds=0.1, clock=lambda: clock[0])
    point = RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90)

    messages = []
    for clock[0] in (0.0, 0.5, 1.2, 1.5):
        messages.append(dispatcher.dispatch(gesture=point, hand=make_hand()).message)

    assert messages[0] == "Cursor moved."
    assert messages[1] == "Cursor resting. Dwell click in 0.7s."
    assert messages[2] == "left_click executed."
    assert messages[3] == "Cursor moved. Move away to click again."
    assert mouse.left_clicks == 1


def test_dwell_click_waits_out_the_click_cooldown_instead_of_giving_up() -> None:
    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="accessibility")
    dispatcher.config = replace(dispatcher.config, click_cooldown_seconds=2.0)
    clock = [0.0]
    dispatcher.cooldown_manager = CooldownManager(default_seconds=0.1, clock=lambda: clock[0])
    point = RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90)

    # Rest at the first spot, then move and rest again before the 2 s cooldown is over.
    for frame in range(41):
        clock[0] = frame / 10
        hand = make_hand() if frame <= 13 else make_hand(index_x=0.60)
        dispatcher.dispatch(gesture=point, hand=hand)

    assert mouse.left_clicks == 2


def test_dwell_countdown_never_reads_zero() -> None:
    dispatcher, _, _, _, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="accessibility")
    clock = [0.0]
    dispatcher.cooldown_manager = CooldownManager(default_seconds=0.1, clock=lambda: clock[0])
    point = RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90)

    dispatcher.dispatch(gesture=point, hand=make_hand())
    clock[0] = 1.19
    message = dispatcher.dispatch(gesture=point, hand=make_hand()).message

    assert message == "Cursor resting. Dwell click in 0.1s."


def test_security_resume_gesture_without_permission_reports_that_the_pause_ended(tmp_path: Path) -> None:
    # No shipped profile maps security_resume, so this uses a profile of its own.
    profiles = tmp_path / "gestures.yaml"
    profiles.write_text("profiles:\n  default:\n    mouse:\n      peace: security_resume\n", encoding="utf-8")
    dispatcher, _, _, _, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path=profiles)
    safety = SafetyManager(safe_mode=True, require_permission=True)
    safety.pause_control()
    dispatcher.safety_manager = safety

    result = dispatcher.dispatch(gesture=RecognizedGesture(GestureType.PEACE, confidence=0.90), hand=make_hand())

    assert not safety.paused
    assert not result.executed
    assert result.message == "Pause ended. Desktop control stays off without permission."


def dwell_dispatcher() -> tuple[ActionDispatcher, FakeMouse, list[float]]:
    dispatcher, mouse, _, _, _ = make_dispatcher()
    dispatcher.profile_manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="accessibility")
    clock = [0.0]
    dispatcher.cooldown_manager = CooldownManager(default_seconds=0.1, clock=lambda: clock[0])
    return dispatcher, mouse, clock


POINT = RecognizedGesture(GestureType.INDEX_POINT, confidence=0.90)


def test_dwell_click_blocked_by_policy_is_tried_once_per_rest() -> None:
    dispatcher, mouse, clock = dwell_dispatcher()
    dispatcher.action_policy = ActionPolicy({"left_click": "high"})
    attempts = 0

    for frame in range(31):
        clock[0] = frame / 10
        result = dispatcher.dispatch(gesture=POINT, hand=make_hand())
        attempts += result.action_name == "left_click"

    assert attempts == 1
    assert mouse.left_clicks == 0


def test_dwell_wait_starts_again_after_a_preview_frame() -> None:
    dispatcher, mouse, clock = dwell_dispatcher()

    for frame in range(19):
        clock[0] = frame / 10
        mouse.desktop_control_enabled = frame != 10
        dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert mouse.left_clicks == 0


def test_dwell_wait_starts_again_after_a_direct_action() -> None:
    dispatcher, mouse, clock = dwell_dispatcher()

    for frame in range(19):
        clock[0] = frame / 10
        if frame == 10:
            dispatcher.dispatch_action("play_pause")
        dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert mouse.left_clicks == 0


def test_dwell_spot_is_freed_after_the_hand_has_been_gone_a_while() -> None:
    dispatcher, mouse, clock = dwell_dispatcher()

    for frame in range(15):
        clock[0] = frame / 10
        dispatcher.dispatch(gesture=POINT, hand=make_hand())
    for frame in range(15, 18):
        clock[0] = frame / 10
        dispatcher.dispatch(gesture=None, hand=None)
    for frame in range(18, 32):
        clock[0] = frame / 10
        dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert mouse.left_clicks == 2


def test_dwell_spot_stays_used_up_across_one_missing_frame() -> None:
    dispatcher, mouse, clock = dwell_dispatcher()

    for frame in range(32):
        clock[0] = frame / 10
        if frame == 15:
            dispatcher.dispatch(gesture=None, hand=None)
        else:
            dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert mouse.left_clicks == 1


def test_hud_says_to_move_away_after_a_dwell_click() -> None:
    dispatcher, _, clock = dwell_dispatcher()

    for frame in range(14):
        clock[0] = frame / 10
        result = dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert result.message == "Cursor moved. Move away to click again."


class SmoothedMouse(FakeMouse):
    """Counts smoothing steps, as the real controller advances its smoother on every target."""

    def __init__(self) -> None:
        super().__init__()
        self.targets = 0

    def preview_target(self, normalized_x: float, normalized_y: float) -> CursorPosition:
        self.targets += 1
        return super().preview_target(normalized_x, normalized_y)


def test_a_dwell_click_frame_moves_the_smoother_only_once() -> None:
    dispatcher, _, clock = dwell_dispatcher()
    mouse = SmoothedMouse()
    dispatcher.mouse = mouse

    for frame in range(13):
        clock[0] = frame / 10
        result = dispatcher.dispatch(gesture=POINT, hand=make_hand())

    assert result.action_name == "left_click"
    assert mouse.targets == 13
