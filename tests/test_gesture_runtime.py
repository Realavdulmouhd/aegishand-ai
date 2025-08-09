from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aegishand.camera.camera_stream import CameraStreamError
from aegishand.control.system_controller import SystemActionResult
from aegishand.drawing.air_canvas import AirCanvas, DrawingStatus
from aegishand.gestures.gesture_types import GestureType
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.runtime.gesture_runtime import RUNTIME_KEYS, GestureSession, run_session_loop
from aegishand.runtime.recording import SessionRecorder, load_recording
from aegishand.safety.cooldown import CooldownManager
from aegishand.safety.safety_manager import SafetyManager
from aegishand.vision.hand_tracker import HandTrackingResult
from aegishand.vision.landmark_utils import NormalizedLandmark
from fakes import (
    FakeCamera,
    FakeClock,
    FakeDisplay,
    FakeHand,
    FakeMouse,
    FakeTracker,
    NoTwoHands,
    PassThroughHUD,
    RecordingEventLogger,
    ScriptedRecognizer,
    ScriptedTracker,
    ScriptedTwoHands,
    make_frame,
)

NO_KEY = -1


def make_session(
    gestures: list[GestureType],
    mouse: FakeMouse | None = None,
    event_logger: RecordingEventLogger | None = None,
    air_canvas: AirCanvas | None = None,
    mode: str = "mouse",
    confirm_frames: int = 1,
    cooldown: CooldownManager | None = None,
    grant_permission: bool = True,
) -> tuple[GestureSession, SafetyManager, ModeManager]:
    mode_manager = ModeManager()
    mode_manager.set_mode(mode)
    safety = SafetyManager(safe_mode=True, require_permission=True)

    if grant_permission:
        safety.request_control_permission()

    session = GestureSession(
        mode_manager=mode_manager,
        profile_manager=ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="default"),
        safety_manager=safety,
        cooldown_manager=cooldown or CooldownManager(default_seconds=0.0),
        recognizer=ScriptedRecognizer(gestures),
        two_hand_recognizer=NoTwoHands(),
        hud=PassThroughHUD(),
        mouse_controller=mouse,
        air_canvas=air_canvas,
        event_logger=event_logger,
        gesture_confirm_frames=confirm_frames,
    )
    return session, safety, mode_manager


def test_dropped_frame_releases_held_drag() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PINCH], mouse=mouse)
    camera = FakeCamera([make_frame(), None])
    drag_state_at_each_poll: list[bool] = []
    display = FakeDisplay(
        [NO_KEY, ord("q")],
        on_poll=lambda: drag_state_at_each_poll.append(mouse.drag_active),
    )

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert drag_state_at_each_poll[:2] == [True, False]


def test_keys_still_work_while_camera_returns_no_frames() -> None:
    session, safety, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())
    camera = FakeCamera([None, None, None])
    display = FakeDisplay([ord("e"), NO_KEY, ord("q")])

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert safety.emergency_stopped is True


def test_camera_that_stops_delivering_frames_ends_the_loop() -> None:
    session, _, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())
    camera = FakeCamera([])
    display = FakeDisplay([NO_KEY] * 50)

    with pytest.raises(CameraStreamError):
        run_session_loop(
            session,
            camera,
            FakeTracker(),
            display,
            camera_timeout_seconds=2.0,
            clock=FakeClock(step=0.5),
        )


def test_crash_inside_loop_still_releases_drag() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PINCH], mouse=mouse)
    camera = FakeCamera([make_frame(), make_frame()])
    tracker = FakeTracker(fail_after=1)
    display = FakeDisplay([NO_KEY, NO_KEY])

    with pytest.raises(RuntimeError):
        run_session_loop(session, camera, tracker, display, clock=FakeClock(step=0.0))

    assert mouse.drag_active is False


def test_keyboard_mode_change_releases_drag() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PINCH], mouse=mouse)
    camera = FakeCamera([make_frame(), make_frame()])
    drag_state_at_each_poll: list[bool] = []
    display = FakeDisplay(
        [ord("3"), NO_KEY],
        on_poll=lambda: drag_state_at_each_poll.append(mouse.drag_active),
    )

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    # Frame 1 starts the drag, key 3 switches to media mode; frame 2 must not still be dragging.
    assert drag_state_at_each_poll[:2] == [True, False]


def test_continuous_cursor_movement_is_logged_once() -> None:
    events = RecordingEventLogger()
    session, _, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse(), event_logger=events)
    camera = FakeCamera([make_frame() for _ in range(10)])
    display = FakeDisplay([NO_KEY] * 10 + [ord("q")])

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert len(events.of_type("action_dispatch")) == 1


def test_drawing_logs_start_not_every_point() -> None:
    events = RecordingEventLogger()
    session, _, _ = make_session(
        [GestureType.INDEX_POINT],
        event_logger=events,
        air_canvas=AirCanvas(),
        mode="drawing",
    )
    camera = FakeCamera([make_frame() for _ in range(10)])
    display = FakeDisplay([NO_KEY] * 10 + [ord("q")])

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert len(events.of_type("drawing")) == 1


def test_one_frame_of_peace_does_not_click_with_default_confirmation() -> None:
    mouse = FakeMouse()
    gestures = [GestureType.INDEX_POINT, GestureType.PEACE, GestureType.INDEX_POINT, GestureType.INDEX_POINT]
    session, _, _ = make_session(gestures, mouse=mouse, confirm_frames=3)
    camera = FakeCamera([make_frame() for _ in range(4)])
    display = FakeDisplay([NO_KEY] * 4 + [ord("q")])

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert mouse.left_clicks == 0


def test_steady_peace_clicks_once_after_confirmation() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PEACE], mouse=mouse, confirm_frames=3)
    camera = FakeCamera([make_frame() for _ in range(8)])
    display = FakeDisplay([NO_KEY] * 8 + [ord("q")])

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert mouse.left_clicks == 1


class _Slides:
    desktop_control_enabled = True

    def __init__(self) -> None:
        self.calls: list[str] = []

    def presentation_next(self) -> SystemActionResult:
        self.calls.append("presentation_next")
        return SystemActionResult(True, "Next slide executed.")


def _slide_session() -> tuple[GestureSession, _Slides]:
    slides = _Slides()
    session, _, _ = make_session([GestureType.INDEX_POINT], confirm_frames=3, mode="presentation")
    session.dispatcher.system = slides
    session.dispatcher.config = replace(session.dispatcher.config, presentation_cooldown_seconds=0.0)
    return session, slides


def test_one_dropped_tracking_frame_does_not_repeat_a_held_action() -> None:
    session, slides = _slide_session()
    hand = (FakeHand(),)
    tracker = ScriptedTracker([hand] * 6 + [()] + [hand] * 6)
    camera = FakeCamera([make_frame() for _ in range(13)])
    display = FakeDisplay([NO_KEY] * 13 + [ord("q")])

    run_session_loop(session, camera, tracker, display, clock=FakeClock(step=0.0))

    assert slides.calls == ["presentation_next"]


def test_one_dropped_camera_frame_does_not_repeat_a_held_action() -> None:
    session, slides = _slide_session()
    frames = [make_frame() for _ in range(6)] + [None] + [make_frame() for _ in range(6)]
    display = FakeDisplay([NO_KEY] * 13 + [ord("q")])

    run_session_loop(session, FakeCamera(frames), FakeTracker(), display, clock=FakeClock(step=0.0))

    assert slides.calls == ["presentation_next"]


def test_emergency_key_releases_held_drag() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PINCH], mouse=mouse)
    camera = FakeCamera([make_frame(), make_frame()])
    states: list[bool] = []
    display = FakeDisplay([ord("e"), NO_KEY], on_poll=lambda: states.append(mouse.drag_active))

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert states[:2] == [True, False]


def test_pause_key_releases_held_drag() -> None:
    mouse = FakeMouse()
    session, safety, _ = make_session([GestureType.PINCH], mouse=mouse)
    camera = FakeCamera([make_frame(), make_frame()])
    states: list[bool] = []
    display = FakeDisplay([ord("p"), NO_KEY], on_poll=lambda: states.append(mouse.drag_active))

    run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.0))

    assert states[:2] == [True, False]
    assert safety.control_enabled is False


def test_one_frame_of_two_hand_lock_does_not_clear_the_canvas() -> None:
    events = RecordingEventLogger()
    session, _, _ = make_session(
        [GestureType.INDEX_POINT], event_logger=events, air_canvas=AirCanvas(), mode="drawing", confirm_frames=3
    )
    session.two_hand_recognizer = ScriptedTwoHands([None] * 5 + [GestureType.TWO_HAND_LOCK] + [None] * 4)
    display = FakeDisplay([NO_KEY] * 10 + [ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(10)]), FakeTracker(), display, clock=FakeClock(0))

    assert not [event for event in events.of_type("drawing") if event[1] == "Canvas cleared."]


def test_one_frame_of_fist_pauses_at_once() -> None:
    session, safety, _ = make_session([GestureType.INDEX_POINT, GestureType.FIST], mouse=FakeMouse(), confirm_frames=3)
    display = FakeDisplay([NO_KEY, ord("q")])

    run_session_loop(session, FakeCamera([make_frame(), make_frame()]), FakeTracker(), display, clock=FakeClock(0))

    assert safety.control_enabled is False


def test_single_zoom_event_reaches_presentation_zoom() -> None:
    class Zoom:
        desktop_control_enabled = True

        def __init__(self) -> None:
            self.calls: list[str] = []

        def presentation_zoom_in(self) -> SystemActionResult:
            self.calls.append("presentation_zoom_in")
            return SystemActionResult(True, "Zoom in executed.")

    zoom = Zoom()
    session, _, _ = make_session([GestureType.OPEN_PALM], mode="presentation", confirm_frames=3)
    session.dispatcher.system = zoom
    session.two_hand_recognizer = ScriptedTwoHands([None, GestureType.TWO_HAND_ZOOM_IN, None])
    display = FakeDisplay([NO_KEY] * 3 + [ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(3)]), FakeTracker(), display, clock=FakeClock(0))

    assert zoom.calls == ["presentation_zoom_in"]


def test_held_volume_gesture_does_not_log_every_cooldown_frame() -> None:
    class Volume:
        desktop_control_enabled = True

        def volume_up(self) -> SystemActionResult:
            return SystemActionResult(True, "Volume up executed.")

    events = RecordingEventLogger()
    session, _, _ = make_session([GestureType.INDEX_POINT], event_logger=events, mode="volume")
    session.dispatcher.system = Volume()
    remaining = iter(0.5 - step * 0.03 for step in range(100))
    session.dispatcher.cooldown_manager.remaining_seconds = lambda *a, **k: next(remaining)  # type: ignore[method-assign]
    display = FakeDisplay([NO_KEY] * 10 + [ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(10)]), FakeTracker(), display, clock=FakeClock(0))

    # One event when it runs, one when the cooldown starts holding it back.
    assert len(events.of_type("action_dispatch")) == 2


def test_dropout_of_exactly_the_release_length_needs_full_confirmation() -> None:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PEACE], mouse=mouse, confirm_frames=3)
    session.dispatcher.config = replace(session.dispatcher.config, click_cooldown_seconds=0.0)
    hand = (FakeHand(),)
    tracker = ScriptedTracker([hand] * 5 + [()] * 3 + [hand])
    recognizer_script = [GestureType.PEACE] * 5 + [GestureType.PEACE] + [GestureType.UNKNOWN] * 4
    session.recognizer = ScriptedRecognizer(recognizer_script)
    display = FakeDisplay([NO_KEY] * 12 + [ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(12)]), tracker, display, clock=FakeClock(0))

    assert mouse.left_clicks == 1


def test_brief_hand_exit_with_real_cooldown_does_not_click_twice() -> None:
    video_time = FakeClock(step=0.0)

    def next_frame() -> None:
        video_time.now += 1 / 30

    mouse = FakeMouse()
    cooldown = CooldownManager(default_seconds=0.0, clock=lambda: video_time.now)
    session, _, _ = make_session([GestureType.PEACE], mouse=mouse, confirm_frames=3, cooldown=cooldown)
    hand = (FakeHand(),)
    tracker = ScriptedTracker([hand] * 5 + [()] * 3 + [hand] * 30)
    display = FakeDisplay([NO_KEY] * 38 + [ord("q")], on_poll=next_frame)

    run_session_loop(session, FakeCamera([make_frame() for _ in range(38)]), tracker, display, clock=FakeClock(0))

    # The default click cooldown (0.55 s) has not passed: the new hold is used up, not retried.
    assert mouse.left_clicks == 1


def test_reason_change_is_logged_even_when_action_and_outcome_stay_the_same() -> None:
    events = RecordingEventLogger()
    session, safety, _ = make_session([GestureType.PEACE], mouse=FakeMouse(), event_logger=events)
    safety.pause_control()
    display = FakeDisplay([NO_KEY, NO_KEY, NO_KEY, NO_KEY, ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(4)]), FakeTracker(), display, clock=FakeClock(0))

    messages = [event[1] for event in events.of_type("action_dispatch")]
    # Blocked because paused, then "already handled" for the rest of the hold.
    assert len(messages) == 2
    assert "paused" in messages[0]


def _click_session() -> tuple[GestureSession, FakeMouse]:
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.PEACE], mouse=mouse, confirm_frames=3)
    session.dispatcher.config = replace(session.dispatcher.config, click_cooldown_seconds=0.0)
    return session, mouse


def test_misread_frame_on_hand_reentry_does_not_click_again() -> None:
    session, mouse = _click_session()
    hand = (FakeHand(),)
    session.recognizer = ScriptedRecognizer(
        [GestureType.PEACE] * 3 + [GestureType.THREE_FINGERS] + [GestureType.PEACE] * 4
    )
    tracker = ScriptedTracker([hand] * 3 + [()] + [hand] * 5)
    display = FakeDisplay([NO_KEY] * 9 + [ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(9)]), tracker, display, clock=FakeClock(0))

    assert mouse.left_clicks == 1


def test_mode_change_does_not_fire_the_held_gesture_in_the_new_mode() -> None:
    session, _ = _click_session()
    system = _Slides()
    session.dispatcher.system = system
    session.recognizer = ScriptedRecognizer([GestureType.INDEX_POINT])
    display = FakeDisplay([NO_KEY, NO_KEY, NO_KEY, ord("5"), NO_KEY, NO_KEY, ord("q")])

    run_session_loop(session, FakeCamera([make_frame() for _ in range(6)]), FakeTracker(), display, clock=FakeClock(0))

    assert system.calls == []


def test_varying_scroll_amounts_are_logged_once() -> None:
    events = RecordingEventLogger()
    mouse = FakeMouse()
    session, _, _ = make_session([GestureType.OPEN_PALM], mouse=mouse, event_logger=events, mode="scroll")
    session.dispatcher.config = replace(session.dispatcher.config, scroll_cooldown_seconds=0.0)
    wrist_heights = [0.30, 0.36, 0.44, 0.49, 0.58, 0.62, 0.71, 0.75]

    def hand_at(y: float) -> FakeHand:
        from aegishand.vision.landmark_utils import NormalizedLandmark

        return FakeHand(landmarks=tuple(NormalizedLandmark(index=i, x=0.4, y=y, z=0.0) for i in range(21)))

    tracker = ScriptedTracker([(hand_at(y),) for y in wrist_heights])
    display = FakeDisplay([NO_KEY] * len(wrist_heights) + [ord("q")])

    run_session_loop(
        session, FakeCamera([make_frame() for _ in wrist_heights]), tracker, display, clock=FakeClock(0)
    )

    scrolled = [event for event in events.of_type("action_dispatch") if event[2]["executed"]]
    assert len(mouse.scroll_amounts) >= 5
    assert len(scrolled) == 1


def test_hud_says_confirming_while_a_gesture_is_pending() -> None:
    session, _ = _click_session()
    hud = session.hud
    display = FakeDisplay([NO_KEY, ord("q")])

    run_session_loop(session, FakeCamera([make_frame()]), FakeTracker(), display, clock=FakeClock(0))

    assert "confirming" in hud.last_status.warning.lower()


def test_loop_records_every_pass_with_its_time_and_key(tmp_path: Path) -> None:
    session, _, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())
    camera = FakeCamera([make_frame(), None, make_frame()])
    display = FakeDisplay([NO_KEY, ord("p"), ord("q")])
    path = tmp_path / "session.jsonl"

    with SessionRecorder(path, profile="default", mode="mouse") as recorder:
        run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.5), recorder=recorder)

    steps = load_recording(path).steps
    assert [step.time for step in steps] == [0.0, 0.5, 1.0]
    assert [step.key for step in steps] == [NO_KEY, ord("p"), ord("q")]
    assert [step.result is None for step in steps] == [False, True, False]
    first = steps[0].result
    assert first is not None and first.hand_count == 1


def test_loop_records_only_the_keys_the_runtime_uses(tmp_path: Path) -> None:
    session, _, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())
    camera = FakeCamera([make_frame(), make_frame(), make_frame()])
    display = FakeDisplay([ord("x"), ord("7"), ord("q")])
    path = tmp_path / "session.jsonl"

    with SessionRecorder(path, profile="default", mode="mouse") as recorder:
        run_session_loop(session, camera, FakeTracker(), display, clock=FakeClock(step=0.5), recorder=recorder)

    assert [step.key for step in load_recording(path).steps] == [NO_KEY, ord("7"), ord("q")]


def test_recorded_frame_time_is_read_after_tracking(tmp_path: Path) -> None:
    # Cooldowns read the clock after tracking, so the recording must too.
    now = [0.0]
    latencies = [0.0, 0.05]

    class SlowTracker(FakeTracker):
        def process_frame(self, image: object) -> HandTrackingResult:
            now[0] += latencies.pop(0)
            return super().process_frame(image)

    session, _, _ = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())
    path = tmp_path / "session.jsonl"

    with SessionRecorder(path, profile="default", mode="mouse") as recorder:
        run_session_loop(
            session,
            FakeCamera([make_frame(), make_frame()]),
            SlowTracker(),
            FakeDisplay([NO_KEY, ord("q")]),
            clock=lambda: now[0],
            recorder=recorder,
        )

    assert [step.time for step in load_recording(path).steps] == [0.0, 0.05]


def test_keys_outside_the_runtime_set_change_nothing() -> None:
    session, safety, mode_manager = make_session([GestureType.INDEX_POINT], mouse=FakeMouse())

    for key in set(range(256)) - RUNTIME_KEYS:
        assert session.handle_key(key) is False, key

    assert safety.control_enabled and not safety.emergency_stopped
    assert mode_manager.get_mode().value == "mouse"


class CountingCanvas(AirCanvas):
    """Notes, for each pass, whether a point was drawn."""

    def __init__(self) -> None:
        super().__init__()
        self.drawn: list[bool] = [False]

    def draw_point(self, landmark: NormalizedLandmark, frame_width: int, frame_height: int) -> DrawingStatus:
        self.drawn[-1] = True
        return super().draw_point(landmark, frame_width, frame_height)

    def next_pass(self) -> None:
        self.drawn.append(False)


def draw_with_keys(keys: list[int], gestures: list[GestureType] | None = None, **options: object) -> list[bool]:
    canvas = CountingCanvas()
    session, _, _ = make_session(
        gestures or [GestureType.INDEX_POINT], air_canvas=canvas, mode="drawing", mouse=FakeMouse(), **options
    )
    run_session_loop(
        session,
        FakeCamera([make_frame() for _ in keys]),
        FakeTracker(),
        FakeDisplay(keys + [ord("q")], on_poll=canvas.next_pass),
        clock=FakeClock(step=0.0),
    )
    # A key is read after its pass has drawn, so it takes effect from the next pass.
    return canvas.drawn[: len(keys)]


def test_emergency_stop_stops_drawing() -> None:
    drawn = draw_with_keys([NO_KEY, NO_KEY, ord("e"), NO_KEY, NO_KEY])

    assert drawn == [True, True, True, False, False]


def test_pause_stops_drawing_until_resumed() -> None:
    drawn = draw_with_keys([NO_KEY, ord("p"), NO_KEY, ord("p"), NO_KEY, NO_KEY])

    assert drawn == [True, True, False, False, True, True]


def test_fist_pause_stops_drawing() -> None:
    gestures = [GestureType.INDEX_POINT, GestureType.FIST, GestureType.INDEX_POINT, GestureType.INDEX_POINT]

    drawn = draw_with_keys([NO_KEY] * 4, gestures=gestures)

    assert drawn == [True, False, False, False]


def test_drawing_works_in_preview_and_pauses_there_too() -> None:
    drawn = draw_with_keys([NO_KEY, ord("p"), NO_KEY, ord("p"), NO_KEY], grant_permission=False)

    assert drawn == [True, True, False, False, True]



class ClearCountingCanvas(AirCanvas):
    def __init__(self) -> None:
        super().__init__()
        self.clears = 0

    def clear(self) -> DrawingStatus:
        self.clears += 1
        return super().clear()


@pytest.mark.parametrize("stop_key", ["e", "p"])
def test_clear_key_does_nothing_while_paused_or_after_an_emergency_stop(stop_key: str) -> None:
    canvas = ClearCountingCanvas()
    session, _, _ = make_session([GestureType.INDEX_POINT], air_canvas=canvas, mode="drawing", mouse=FakeMouse())

    session.handle_key(ord(stop_key))
    session.handle_key(ord("c"))

    assert canvas.clears == 0


def test_pause_key_after_an_emergency_stop_changes_nothing() -> None:
    logger = RecordingEventLogger()
    session, safety, _ = make_session([GestureType.INDEX_POINT], event_logger=logger)

    session.handle_key(ord("e"))
    session.handle_key(ord("p"))
    session.handle_key(ord("p"))

    assert logger.of_type("control_paused") == []
    assert logger.of_type("control_resumed") == []
    assert safety.last_block_reason == "Emergency stop was triggered."


def test_pause_key_without_permission_says_the_pause_ended_not_that_control_resumed() -> None:
    logger = RecordingEventLogger()
    session, safety, _ = make_session([GestureType.INDEX_POINT], event_logger=logger, grant_permission=False)

    session.handle_key(ord("p"))
    session.handle_key(ord("p"))

    assert not safety.paused
    assert not safety.control_enabled
    assert logger.of_type("control_resumed") == []
    assert [message for _, message, _ in logger.of_type("pause_ended")] == [
        "Pause ended. Desktop control stays off without permission."
    ]


@pytest.mark.parametrize("stop_key", ["e", "p"])
def test_clear_gesture_does_nothing_while_paused_or_after_an_emergency_stop(stop_key: str) -> None:
    canvas = ClearCountingCanvas()
    session, _, _ = make_session([GestureType.OPEN_PALM], air_canvas=canvas, mode="drawing", mouse=FakeMouse())
    session.handle_key(ord(stop_key))

    run_session_loop(
        session,
        FakeCamera([make_frame()] * 3),
        FakeTracker(),
        FakeDisplay([NO_KEY, NO_KEY, NO_KEY, ord("q")]),
        clock=FakeClock(step=0.0),
    )

    assert canvas.clears == 0


class PenCountingCanvas(AirCanvas):
    def __init__(self) -> None:
        super().__init__()
        self.lifts = 0

    def lift_pen(self) -> None:
        self.lifts += 1
        super().lift_pen()


@pytest.mark.parametrize("key", ["e", "p", "m"])
def test_pause_emergency_stop_and_mode_change_lift_the_pen(key: str) -> None:
    canvas = PenCountingCanvas()
    session, _, _ = make_session([GestureType.INDEX_POINT], air_canvas=canvas, mode="drawing", mouse=FakeMouse())

    session.handle_key(ord(key))

    assert canvas.lifts == 1
