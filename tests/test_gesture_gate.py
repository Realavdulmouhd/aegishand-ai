from aegishand.gestures.gesture_gate import GestureGate
from aegishand.gestures.gesture_types import GestureType, RecognizedGesture


def g(gesture: GestureType, confidence: float = 0.9) -> RecognizedGesture:
    return RecognizedGesture(gesture=gesture, confidence=confidence)


def test_new_gesture_needs_consecutive_frames() -> None:
    gate = GestureGate(confirm_frames=3)

    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.UNKNOWN
    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.UNKNOWN
    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.PEACE


def test_single_frame_flicker_never_confirms() -> None:
    gate = GestureGate(confirm_frames=3)
    sequence = [GestureType.INDEX_POINT, GestureType.PEACE, GestureType.INDEX_POINT, GestureType.PEACE]

    outputs = [gate.update(g(item)).gesture for item in sequence]

    assert GestureType.PEACE not in outputs


def test_confirmed_gesture_survives_brief_flicker() -> None:
    gate = GestureGate(confirm_frames=3)
    for _ in range(3):
        gate.update(g(GestureType.PINCH))

    assert gate.update(g(GestureType.UNKNOWN, 0.2)).gesture is GestureType.PINCH
    assert gate.update(g(GestureType.PINCH)).gesture is GestureType.PINCH


def test_stop_gestures_and_hand_loss_apply_immediately() -> None:
    for stop in (GestureType.FIST, GestureType.TWO_HAND_LOCK, GestureType.NO_HAND):
        gate = GestureGate(confirm_frames=3)
        for _ in range(3):
            gate.update(g(GestureType.PINCH))

        assert gate.update(g(stop)).gesture is stop


def test_reset_forgets_confirmed_gesture() -> None:
    gate = GestureGate(confirm_frames=2)
    gate.update(g(GestureType.PEACE))
    gate.update(g(GestureType.PEACE))

    gate.reset()

    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.UNKNOWN


def test_one_frame_confirmation_passes_through() -> None:
    gate = GestureGate(confirm_frames=1)

    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.PEACE


def test_same_gesture_after_short_dropout_continues_at_once() -> None:
    gate = GestureGate(confirm_frames=3)
    for _ in range(3):
        gate.update(g(GestureType.INDEX_POINT))

    assert gate.update(g(GestureType.NO_HAND, 0.0)).gesture is GestureType.NO_HAND
    assert gate.update(g(GestureType.INDEX_POINT)).gesture is GestureType.INDEX_POINT


def test_different_gesture_after_dropout_still_needs_confirmation() -> None:
    gate = GestureGate(confirm_frames=3)
    for _ in range(3):
        gate.update(g(GestureType.INDEX_POINT))
    gate.update(g(GestureType.NO_HAND, 0.0))

    assert gate.update(g(GestureType.PEACE)).gesture is not GestureType.PEACE


def test_long_dropout_requires_full_confirmation_again() -> None:
    gate = GestureGate(confirm_frames=3)
    for _ in range(3):
        gate.update(g(GestureType.INDEX_POINT))
    for _ in range(4):
        gate.update(g(GestureType.NO_HAND, 0.0))

    assert gate.update(g(GestureType.INDEX_POINT)).gesture is not GestureType.INDEX_POINT


def test_one_misread_frame_after_dropout_keeps_the_continuation() -> None:
    gate = GestureGate(confirm_frames=3, max_dropout_frames=2)
    for _ in range(3):
        gate.update(g(GestureType.PEACE))
    gate.update(g(GestureType.NO_HAND, 0.0))
    gate.update(g(GestureType.THREE_FINGERS))

    assert gate.update(g(GestureType.PEACE)).gesture is GestureType.PEACE


def test_negative_dropout_window_is_rejected() -> None:
    import pytest

    with pytest.raises(ValueError):
        GestureGate(confirm_frames=3, max_dropout_frames=-1)


def test_gate_reports_when_it_is_confirming() -> None:
    gate = GestureGate(confirm_frames=3)
    gate.update(g(GestureType.PEACE))

    assert gate.confirming is GestureType.PEACE

    gate.update(g(GestureType.PEACE))
    gate.update(g(GestureType.PEACE))

    assert gate.confirming is None
