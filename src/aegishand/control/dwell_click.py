from __future__ import annotations

from math import hypot

from aegishand.control.mouse_controller import CursorPosition
from aegishand.profiles.profile_manager import DwellClickSettings


class DwellClicker:
    """
    Says when to click because the cursor has rested in one place.

    The wait starts where the cursor first stops. After a click, the spot where
    the cursor was when it clicked cannot click again until the cursor has left
    the circle around it. The caller resets the wait whenever the cursor stops
    following the hand, so a pause, a lost hand or another gesture never counts
    as resting. A plain reset keeps the clicked spot, so one bad frame cannot
    click it twice; the caller forgets it after a longer gap.
    """

    def __init__(self) -> None:
        self._anchor: CursorPosition | None = None
        self._since = 0.0
        self._clicked_at: CursorPosition | None = None

    def update(self, position: CursorPosition, now: float, settings: DwellClickSettings) -> bool:
        """Note where the cursor is. True means click now."""
        if self._clicked_at is not None:
            if _distance(position, self._clicked_at) <= settings.radius_pixels:
                return False

            self._clicked_at = None

        if self._anchor is None or _distance(position, self._anchor) > settings.radius_pixels:
            self._anchor = position
            self._since = now
            return False

        if now - self._since < settings.seconds:
            return False

        self._clicked_at = position
        self._anchor = None
        return True

    @property
    def waiting_to_leave(self) -> bool:
        """True after a click, until the cursor leaves the clicked spot."""
        return self._clicked_at is not None

    def retry(self) -> None:
        """Try the click again on the next frame, for a click that was only held back by its cooldown."""
        if self._clicked_at is not None:
            self._anchor = self._clicked_at
            self._clicked_at = None
            # Already due: the wait was served before the cooldown held it back.
            self._since = float("-inf")

    def remaining_seconds(self, now: float, settings: DwellClickSettings) -> float | None:
        """Time left before the next click, or None when no click is on the way."""
        if self._anchor is None:
            return None

        return max(0.0, settings.seconds - (now - self._since))

    def reset(self, forget_click: bool = False) -> None:
        """Start the wait again. The clicked spot stays used up unless ``forget_click``."""
        self._anchor = None

        if forget_click:
            self._clicked_at = None


def _distance(first: CursorPosition, second: CursorPosition) -> float:
    return hypot(first.x - second.x, first.y - second.y)
