from __future__ import annotations

import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from aegishand.gestures.rule_based_recognizer import RuleBasedGestureRecognizer
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.runtime.gesture_runtime import GestureSession, run_session_loop
from aegishand.runtime.recording import RecordedStep, Recording, RecordingError, SessionRecorder, load_recording
from aegishand.runtime.replay import DesktopCall, ReplayReport, replay_recording
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.vision.hand_tracker import HandTrackingResult
from fakes import (
    FakeCamera,
    FakeDisplay,
    FakeHand,
    FakeMouse,
    NoTwoHands,
    PassThroughHUD,
    ScriptedTracker,
    make_frame,
    make_posed_hand,
)

NO_KEY = -1
FRAME_SECONDS = 1 / 30

PEACE = make_posed_hand(thumb=False, index=True, middle=True, ring=False, pinky=False)
POINT = make_posed_hand(thumb=False, index=True, middle=False, ring=False, pinky=False)
FIST = make_posed_hand(thumb=False, index=False, middle=False, ring=False, pinky=False)
PALM = make_posed_hand(thumb=True, index=True, middle=True, ring=True, pinky=True)


def build_recording(
    poses: Sequence[FakeHand | None | str],
    mode: str = "mouse",
    keys: dict[int, str] | None = None,
    profile: str = "default",
) -> Recording:
    """One step per pose at 30 frames a second. ``None`` is no hand, "missing" is no camera frame."""
    steps = []

    for number, pose in enumerate(poses):
        if pose == "missing":
            result = None
        else:
            hands = () if pose is None else (pose,)
            result = HandTrackingResult(hands=hands, frame_width=640, frame_height=480, timestamp=0.0)  # type: ignore[arg-type]

        key = ord(keys[number]) if keys and number in keys else NO_KEY
        steps.append(RecordedStep(time=number * FRAME_SECONDS, result=result, key=key))

    return Recording(profile=profile, mode=mode, steps=tuple(steps))


def replay(recording: Recording, **options: Any) -> ReplayReport:
    profiles = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile=recording.profile)
    return replay_recording(recording, profile_manager=profiles, **options)


def test_steady_peace_clicks_once() -> None:
    report = replay(build_recording([PEACE] * 30))

    assert report.count("left_click") == 1


def test_one_frame_of_peace_between_pointing_does_not_click() -> None:
    report = replay(build_recording([POINT] * 5 + [PEACE] + [POINT] * 5))

    assert report.count("left_click") == 0
    assert report.count("move_cursor") > 0


def test_cooldown_follows_recorded_time_not_replay_speed() -> None:
    # Hand away for 10 frames (a third of a second), shorter than the 0.55 s click cooldown.
    short_gap = replay(build_recording([PEACE] * 5 + [None] * 10 + [PEACE] * 5))
    # Hand away for a full second.
    long_gap = replay(build_recording([PEACE] * 5 + [None] * 30 + [PEACE] * 5))

    assert short_gap.count("left_click") == 1
    assert long_gap.count("left_click") == 2


def test_recorded_emergency_stop_blocks_later_actions() -> None:
    report = replay(build_recording([POINT] * 3 + [None] * 5 + [PEACE] * 10, keys={2: "e"}))

    assert report.count("left_click") == 0
    assert report.emergency_stop_time == pytest.approx(2 * FRAME_SECONDS)


def test_fist_pauses_and_later_gestures_do_nothing() -> None:
    report = replay(build_recording([FIST] * 3 + [None] * 5 + [PEACE] * 10))

    assert report.count("left_click") == 0


def test_missing_camera_frames_are_counted() -> None:
    report = replay(build_recording([POINT, "missing", "missing", POINT]))

    assert report.steps == 4
    assert report.missing_frames == 2


def test_replay_uses_the_mode_the_recording_started_in() -> None:
    report = replay(build_recording([PEACE] * 10, mode="media"))

    assert report.count("next_track") == 1
    assert report.count("left_click") == 0


def test_safe_mode_blocks_actions_marked_high_risk() -> None:
    policy = ActionPolicy({"left_click": "high"})

    report = replay(build_recording([PEACE] * 10), action_policy=policy, safe_mode=True)

    assert report.count("left_click") == 0


def test_replay_never_imports_pyautogui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pyautogui", None)  # any import would raise

    report = replay(build_recording([PEACE] * 10 + [POINT] * 10))

    assert report.count("left_click") == 1


def test_empty_recording_replays_to_an_empty_report() -> None:
    report = replay(Recording(profile="default", mode="mouse", steps=()))

    assert report.steps == 0
    assert report.calls == ()


def test_recording_with_an_unknown_mode_fails_clearly() -> None:
    with pytest.raises(RecordingError, match="unknown mode 'juggling'"):
        replay(build_recording([PEACE], mode="juggling"))


def shifted(hand: FakeHand, dy: float) -> FakeHand:
    return replace(hand, landmarks=tuple(replace(point, y=point.y + dy) for point in hand.landmarks))


def record_and_replay(
    tmp_path: Path, poses: list[tuple[FakeHand, ...] | None], keys: dict[int, str] | None = None
) -> tuple[FakeMouse, ReplayReport]:
    """Run a live session over ``poses`` (``None`` is a missing camera frame), recording it, then replay it."""
    keys = keys or {}
    clock_now = [0.0]
    key_script = [ord(keys[number]) if number in keys else NO_KEY for number in range(len(poses))] + [ord("q")]

    def tick() -> None:
        clock_now[0] += FRAME_SECONDS

    mode_manager = ModeManager()
    mode_manager.set_mode("mouse")
    safety = SafetyManager(safe_mode=True, require_permission=True)
    safety.request_control_permission()
    mouse = FakeMouse()
    session = GestureSession(
        mode_manager=mode_manager,
        profile_manager=ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="default"),
        safety_manager=safety,
        cooldown_manager=CooldownManager(default_seconds=0.0, clock=lambda: clock_now[0]),
        recognizer=RuleBasedGestureRecognizer(),
        two_hand_recognizer=NoTwoHands(),
        hud=PassThroughHUD(),
        mouse_controller=mouse,
    )
    path = tmp_path / "session.jsonl"

    with SessionRecorder(path, profile="default", mode="mouse") as recorder:
        run_session_loop(
            session,
            FakeCamera([None if pose is None else make_frame() for pose in poses] + [make_frame()]),
            ScriptedTracker([pose for pose in poses if pose is not None]),
            FakeDisplay(key_script, on_poll=tick),
            clock=lambda: clock_now[0],
            recorder=recorder,
        )

    return mouse, replay(load_recording(path))


def assert_same_mouse_calls(mouse: FakeMouse, report: ReplayReport) -> None:
    assert report.count("drag") == mouse.drag_starts
    assert report.count("end_drag") == mouse.mouse_up_count
    assert report.count("left_click") == mouse.left_clicks
    assert report.count("right_click") == mouse.right_clicks
    assert report.count("scroll") == len(mouse.scroll_amounts)


def test_replay_of_a_recorded_session_matches_what_the_session_did(tmp_path: Path) -> None:
    poses = [(PEACE,)] * 8 + [()] * 40 + [(PEACE,)] * 8 + [(POINT,)] * 6 + [(FIST,)] * 4 + [(PEACE,)] * 8

    mouse, report = record_and_replay(tmp_path, poses)

    assert mouse.left_clicks == 2
    assert_same_mouse_calls(mouse, report)


def test_replay_matches_drag_scroll_and_recorded_keys(tmp_path: Path) -> None:
    pinch = make_posed_hand(thumb=False, index=True, middle=False, ring=False, pinky=False, pinch=True)
    three = make_posed_hand(thumb=False, index=True, middle=True, ring=True, pinky=False)
    palm = make_posed_hand(thumb=True, index=True, middle=True, ring=True, pinky=True)
    palm_moving: list[tuple[FakeHand, ...] | None] = [(shifted(palm, -0.2 + 0.03 * step),) for step in range(12)]
    poses: list[tuple[FakeHand, ...] | None] = (
        [(pinch,)] * 8  # 0-7
        + [(three,)] * 6  # 8-13
        + palm_moving  # 14-25
        + [(PEACE,)] * 8  # 26-33
        + [(POINT,)] * 4  # 34-37
        + [(PEACE,)] * 8  # 38-45
    )
    # P during the scroll stops it until P resumes; "2" picks scroll mode, where peace does not click.
    mouse, report = record_and_replay(tmp_path, poses, keys={17: "p", 22: "p", 36: "2"})

    assert mouse.drag_starts == 1 and mouse.right_clicks == 1 and mouse.left_clicks == 1
    assert mouse.scroll_amounts
    assert_same_mouse_calls(mouse, report)


def test_replay_matches_missing_frames_and_an_emergency_stop(tmp_path: Path) -> None:
    pinch = make_posed_hand(thumb=False, index=True, middle=False, ring=False, pinky=False, pinch=True)
    poses: list[tuple[FakeHand, ...] | None] = (
        [(pinch,)] * 6 + [None] * 3 + [(pinch,)] * 6 + [(PEACE,)] * 6 + [None] * 2 + [(POINT,)] * 20 + [(PEACE,)] * 6
    )
    # Without the emergency stop the second peace would click again.
    mouse, report = record_and_replay(tmp_path, poses, keys={25: "e"})

    assert mouse.drag_starts == 2 and mouse.left_clicks == 1
    assert report.missing_frames == 5
    assert_same_mouse_calls(mouse, report)


def report_of(calls: list[tuple[float, str]], duration: float = 30.0) -> ReplayReport:
    return ReplayReport(
        steps=900,
        missing_frames=0,
        duration=duration,
        emergency_stop_time=None,
        calls=tuple(DesktopCall(time=time, action=action) for time, action in calls),
    )


def test_cursor_moves_and_button_releases_are_not_triggers() -> None:
    report = report_of([(0.1 * step, "move_cursor") for step in range(50)] + [(6.0, "drag"), (7.0, "end_drag")])

    assert report.triggers() == 1


def test_each_click_and_drag_start_is_a_trigger() -> None:
    report = report_of([(1.0, "left_click"), (1.6, "left_click"), (2.0, "drag")])

    assert report.trigger_counts() == {"left_click": 2, "drag": 1}
    assert report.triggers_per_minute() == 6.0


def test_a_run_of_repeating_calls_is_one_trigger_until_a_long_gap() -> None:
    scroll_burst = [(1.0 + 0.1 * step, "scroll") for step in range(10)]
    volume_hold = [(5.0 + 0.55 * step, "volume_up") for step in range(9)]
    later_scroll = [(20.0, "scroll")]

    report = report_of(scroll_burst + volume_hold + later_scroll)

    assert report.trigger_counts() == {"scroll": 2, "volume_up": 1}


def test_held_volume_gesture_in_a_replay_is_one_trigger() -> None:
    report = replay(build_recording([POINT] * 150, mode="volume"))

    assert report.count("volume_up") > 1
    assert report.trigger_counts() == {"volume_up": 1}


def test_triggers_per_minute_is_unknown_for_an_instant_recording() -> None:
    report = ReplayReport(steps=1, missing_frames=0, duration=0.0, emergency_stop_time=None, calls=())

    assert report.triggers_per_minute() is None



def moved(hand: FakeHand, dx: float) -> FakeHand:
    return replace(hand, landmarks=tuple(replace(point, x=point.x + dx) for point in hand.landmarks))


def accessibility(poses: Sequence[FakeHand | None | str], keys: dict[int, str] | None = None) -> ReplayReport:
    return replay(build_recording(poses, keys=keys, profile="accessibility"))


SECONDS = 30  # frames


def test_dwell_a_still_pointing_hand_clicks_once() -> None:
    report = accessibility([POINT] * (3 * SECONDS))

    assert report.count("left_click") == 1


def test_dwell_a_moving_pointing_hand_never_clicks() -> None:
    drifting = [moved(POINT, 0.01 * frame) for frame in range(3 * SECONDS)]

    report = accessibility(drifting)

    assert report.count("left_click") == 0
    assert report.count("move_cursor") > 0


def test_dwell_rest_move_rest_clicks_twice() -> None:
    first_rest = [POINT] * (2 * SECONDS)
    move = [moved(POINT, 0.01 * frame) for frame in range(1, 11)]
    second_rest = [moved(POINT, 0.1)] * (2 * SECONDS)

    report = accessibility(first_rest + move + second_rest)

    assert report.count("left_click") == 2


REST = [POINT] * SECONDS  # one second, just short of the 1.2 s dwell


def test_dwell_rest_long_enough_clicks_when_nothing_interrupts() -> None:
    # The check the two tests below lean on: this many frames does click.
    assert accessibility(REST + [POINT] * 13).count("left_click") == 1


def test_dwell_wait_starts_again_after_a_pause() -> None:
    report = accessibility(REST + [POINT] * 13, keys={SECONDS: "p", SECONDS + 2: "p"})

    assert report.count("left_click") == 0


def test_dwell_does_not_click_after_an_emergency_stop() -> None:
    report = accessibility(REST + [POINT] * (2 * SECONDS), keys={SECONDS: "e"})

    assert report.count("left_click") == 0


def test_dwell_does_not_click_while_the_next_gesture_is_being_confirmed() -> None:
    almost = [POINT] * 37  # rests 1.13 s, then the hand changes
    odd = make_posed_hand(thumb=False, index=True, middle=False, ring=False, pinky=True)

    assert accessibility(almost + [PEACE] * 2 + [None] * 5).count("left_click") == 0
    assert accessibility(almost + [odd] * 2 + [None] * 5).count("left_click") == 0


def test_dwell_wait_starts_again_after_the_hand_is_lost() -> None:
    short_rest: list[FakeHand | None] = [POINT] * (SECONDS * 2 // 3)

    report = accessibility(short_rest + [None] * 5 + short_rest)

    assert report.count("left_click") == 0


def test_dwell_wait_starts_again_after_another_gesture() -> None:
    short_rest = [POINT] * (SECONDS * 2 // 3)

    # Open palm scrolls in this profile. Fist would pause, which proves nothing here.
    report = accessibility(short_rest + [PALM] * 3 + short_rest)

    assert report.count("left_click") == 0


def test_default_profile_has_no_dwell_click() -> None:
    report = replay(build_recording([POINT] * (3 * SECONDS)))

    assert report.count("left_click") == 0


def test_dwell_click_is_blocked_when_the_policy_marks_left_click_high_risk() -> None:
    recording = build_recording([POINT] * (3 * SECONDS), profile="accessibility")

    report = replay(recording, action_policy=ActionPolicy({"left_click": "high"}), safe_mode=True)

    assert report.count("left_click") == 0
    assert report.count("move_cursor") > 0


@pytest.mark.parametrize("blip", ["odd", None])
def test_dwell_does_not_click_again_on_the_same_spot_after_one_bad_frame(blip: str | None) -> None:
    odd = make_posed_hand(thumb=False, index=True, middle=False, ring=False, pinky=True)
    bad_frame = odd if blip == "odd" else None

    report = accessibility([POINT] * (2 * SECONDS) + [bad_frame] + [POINT] * (2 * SECONDS))

    assert report.count("left_click") == 1
