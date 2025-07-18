from __future__ import annotations

from math import hypot

from aegishand.control.mouse_controller import CursorPosition
from aegishand.profiles.profile_manager import DwellClickSettings


class DwellClicker:
    """
    Says when to click because the cursor has rested in one place.

    The wait starts where the cursor first stops. It clicks once, and waits
    again only after the cursor leaves the circle around that spot. The caller
    resets it whenever the cursor stops following the hand, so a pause, a lost
    hand or another gesture never counts as resting.
    """

    def __init__(self) -> None:
        self._anchor: CursorPosition | None = None
        self._since = 0.0
        self._clicked = False

    def update(self, position: CursorPosition, now: float, settings: DwellClickSettings) -> bool:
        """Note where the cursor is. True means click now."""
        if self._anchor is None or self._distance(position) > settings.radius_pixels:
            self._anchor = position
            self._since = now
            self._clicked = False
            return False

        if self._clicked or now - self._since < settings.seconds:
            return False

        self._clicked = True
        return True

    def retry(self) -> None:
        """Try the click again on the next frame, for a click that was only held back by its cooldown."""
        self._clicked = False

    def remaining_seconds(self, now: float, settings: DwellClickSettings) -> float | None:
        """Time left before the next click, or None when no click is on the way."""
        if self._anchor is None or self._clicked:
            return None

        return max(0.0, settings.seconds - (now - self._since))

    def reset(self) -> None:
        self._anchor = None
        self._clicked = False

    def _distance(self, position: CursorPosition) -> float:
        assert self._anchor is not None
        return hypot(position.x - self._anchor.x, position.y - self._anchor.y)
