from __future__ import annotations

from aegishand.gestures.gesture_types import GestureType, RecognizedGesture

# Gestures that only stop or pause control. They take effect on the first
# frame, because reacting late to them is worse than reacting early.
IMMEDIATE_GESTURES = frozenset(
    {
        GestureType.NO_HAND,
        GestureType.FIST,
        GestureType.TWO_HAND_LOCK,
    }
)


class GestureGate:
    """
    Filters single-frame recognition noise before gestures reach the dispatcher.

    A new gesture is confirmed only after ``confirm_frames`` consecutive frames.
    Until then the previously confirmed gesture stays in effect, so a one-frame
    flicker can neither trigger an action nor end one. Stop gestures and loss
    of the hand are confirmed at once.
    """

    def __init__(self, confirm_frames: int = 3) -> None:
        if confirm_frames < 1:
            raise ValueError("confirm_frames must be at least 1.")

        self.confirm_frames = confirm_frames
        self._confirmed: RecognizedGesture | None = None
        self._candidate: GestureType | None = None
        self._candidate_frames = 0

    def update(self, gesture: RecognizedGesture) -> RecognizedGesture:
        if gesture.gesture in IMMEDIATE_GESTURES:
            self._confirmed = gesture
            self._candidate = None
            self._candidate_frames = 0
            return gesture

        if gesture.gesture == self._candidate:
            self._candidate_frames += 1
        else:
            self._candidate = gesture.gesture
            self._candidate_frames = 1

        confirmed_now = self._candidate_frames >= self.confirm_frames
        same_as_confirmed = self._confirmed is not None and self._confirmed.gesture == gesture.gesture

        if confirmed_now or same_as_confirmed:
            self._confirmed = gesture

        if self._confirmed is None:
            return RecognizedGesture.unknown(finger_state=gesture.finger_state)

        return self._confirmed

    def reset(self) -> None:
        self._confirmed = None
        self._candidate = None
        self._candidate_frames = 0
