from __future__ import annotations

from typing import Any, Protocol

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None  # type: ignore[assignment]


NO_KEY = -1
KEY_ESCAPE = 27


class DisplayError(RuntimeError):
    """Raised when no preview window can be shown."""


class Display(Protocol):
    def show(self, frame: Any) -> None: ...

    def poll_key(self, delay_ms: int = 1) -> int: ...


class OpenCVDisplay:
    """Shows frames in one OpenCV window and reads keys pressed in it."""

    def __init__(self, title: str) -> None:
        if cv2 is None:
            raise DisplayError("OpenCV is not installed. Run: python -m pip install -r requirements.txt")

        self.title = title

    def show(self, frame: Any) -> None:
        cv2.imshow(self.title, frame)

    def poll_key(self, delay_ms: int = 1) -> int:
        key = int(cv2.waitKey(delay_ms))
        return NO_KEY if key < 0 else key & 0xFF
