from __future__ import annotations

from collections.abc import Callable

from aegishand.gestures.gesture_types import GestureType, RecognizedGesture

# Default set of gestures that skip confirmation. The runtime replaces this
# with a check on what the gesture does in the current mode.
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
    flicker can neither trigger an action nor end one. Gestures for which
    ``is_immediate`` returns True (by default: hand loss, fist, two-hand lock)
    are confirmed at once.

    If the hand drops out for at most ``max_dropout_frames`` frames and comes
    back with the gesture it had before, that gesture continues at once
    instead of being confirmed again. Keep this below the dispatcher's
    ``hold_release_frames``, so a gesture that skips confirmation is never
    also treated as a new hold.
    """

    def __init__(
        self,
        confirm_frames: int = 3,
        is_immediate: Callable[[RecognizedGesture], bool] | None = None,
        max_dropout_frames: int = 2,
    ) -> None:
        if confirm_frames < 1:
            raise ValueError("confirm_frames must be at least 1.")

        if max_dropout_frames < 0:
            raise ValueError("max_dropout_frames cannot be negative.")

        self.confirm_frames = confirm_frames
        self.max_dropout_frames = max_dropout_frames
        self.is_immediate = is_immediate or (lambda gesture: gesture.gesture in IMMEDIATE_GESTURES)
        self._confirmed: RecognizedGesture | None = None
        self._candidate: GestureType | None = None
        self._candidate_frames = 0
        self._before_dropout: GestureType | None = None
        self._dropout_frames = 0

    def update(self, gesture: RecognizedGesture) -> RecognizedGesture:
        if gesture.gesture is GestureType.NO_HAND:
            self._track_dropout()
        elif self._continues_after_dropout(gesture.gesture):
            return self._confirm(gesture)
        elif self._before_dropout is not None:
            # A misread frame while the hand comes back counts toward the
            # dropout window instead of ending it at once.
            self._dropout_frames += 1

            if self._dropout_frames > self.max_dropout_frames:
                self._before_dropout = None

        if gesture.gesture is GestureType.NO_HAND or self.is_immediate(gesture):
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

    @property
    def confirming(self) -> GestureType | None:
        """The gesture waiting for confirmation, if any."""
        if self._candidate is None or self._candidate_frames >= self.confirm_frames:
            return None

        if self._confirmed is not None and self._confirmed.gesture == self._candidate:
            return None

        if self._candidate in (GestureType.NO_HAND, GestureType.UNKNOWN):
            return None

        return self._candidate

    def reset(self) -> None:
        self._confirmed = None
        self._candidate = None
        self._candidate_frames = 0
        self._before_dropout = None
        self._dropout_frames = 0

    def _track_dropout(self) -> None:
        confirmed = self._confirmed.gesture if self._confirmed is not None else None

        if confirmed is not None and confirmed is not GestureType.NO_HAND:
            self._before_dropout = confirmed
            self._dropout_frames = 0

        self._dropout_frames += 1

        if self._dropout_frames > self.max_dropout_frames:
            self._before_dropout = None

    def _continues_after_dropout(self, gesture_type: GestureType) -> bool:
        return self._before_dropout is not None and gesture_type == self._before_dropout

    def _confirm(self, gesture: RecognizedGesture) -> RecognizedGesture:
        self._confirmed = gesture
        self._candidate = gesture.gesture
        self._candidate_frames = self.confirm_frames
        self._before_dropout = None
        self._dropout_frames = 0
        return gesture
