from __future__ import annotations

from aegishand.gestures.gesture_types import GestureType
from aegishand.gestures.rule_based_recognizer import RuleBasedGestureRecognizer
from fakes import make_posed_hand as make_hand


def test_recognizes_open_palm() -> None:
    hand = make_hand(
        thumb=True,
        index=True,
        middle=True,
        ring=True,
        pinky=True,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.OPEN_PALM


def test_recognizes_fist() -> None:
    hand = make_hand(
        thumb=False,
        index=False,
        middle=False,
        ring=False,
        pinky=False,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.FIST


def test_recognizes_index_point() -> None:
    hand = make_hand(
        thumb=False,
        index=True,
        middle=False,
        ring=False,
        pinky=False,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.INDEX_POINT


def test_recognizes_peace() -> None:
    hand = make_hand(
        thumb=False,
        index=True,
        middle=True,
        ring=False,
        pinky=False,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.PEACE


def test_recognizes_three_fingers() -> None:
    hand = make_hand(
        thumb=False,
        index=True,
        middle=True,
        ring=True,
        pinky=False,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.THREE_FINGERS


def test_recognizes_pinch() -> None:
    hand = make_hand(
        thumb=True,
        index=True,
        middle=False,
        ring=False,
        pinky=False,
        pinch=True,
    )

    gesture = RuleBasedGestureRecognizer().recognize(hand)

    assert gesture.gesture == GestureType.PINCH
