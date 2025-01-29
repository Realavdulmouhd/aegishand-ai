"""
Landmark recordings of a runtime session.

A recording keeps, for every pass of the runtime loop, the time, the hand
landmarks MediaPipe returned (or that the camera gave no frame) and the key
pressed. It never holds camera images: the recorder only ever receives
tracking results.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, TextIO

from aegishand.vision.hand_tracker import DetectedHand, HandTrackingResult
from aegishand.vision.landmark_utils import NormalizedLandmark

FORMAT_NAME = "aegishand-landmarks"
FORMAT_VERSION = 1
LANDMARKS_PER_HAND = 21

# Five decimals is well below MediaPipe's own jitter and keeps files small.
DECIMALS = 5


class RecordingError(RuntimeError):
    """Raised when a recording cannot be written or read."""


@dataclass(frozen=True)
class RecordedStep:
    time: float
    result: HandTrackingResult | None
    key: int


@dataclass(frozen=True)
class Recording:
    profile: str
    mode: str
    steps: tuple[RecordedStep, ...]

    @property
    def duration(self) -> float:
        return self.steps[-1].time if self.steps else 0.0


class SessionRecorder:
    """Writes one JSON line per pass of the runtime loop."""

    def __init__(self, path: str | Path, profile: str, mode: str) -> None:
        self.path = Path(path)
        self._start_time: float | None = None

        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._file: TextIO = self.path.open("x", encoding="utf-8")
        except FileExistsError as exc:
            raise RecordingError(f"{self.path} already exists. Choose a new file name for the recording.") from exc
        except OSError as exc:
            raise RecordingError(f"Cannot write recording {self.path}: {exc}") from exc

        self._write({"format": FORMAT_NAME, "version": FORMAT_VERSION, "profile": profile, "mode": mode})

    def record(self, timestamp: float, result: HandTrackingResult | None, key: int) -> None:
        if self._start_time is None:
            self._start_time = timestamp

        step: dict[str, Any] = {"t": round(timestamp - self._start_time, 4), "key": key}

        if result is None:
            step["hands"] = None
        else:
            step["size"] = [result.frame_width, result.frame_height]
            step["hands"] = [_hand_to_json(hand) for hand in result.hands]

        self._write(step)

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> SessionRecorder:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def _write(self, data: dict[str, Any]) -> None:
        try:
            self._file.write(json.dumps(data, separators=(",", ":")) + "\n")
        except OSError as exc:
            raise RecordingError(f"Cannot write recording {self.path}: {exc}") from exc


def load_recording(path: str | Path) -> Recording:
    path = Path(path)

    try:
        # utf-8-sig also accepts the byte order mark some Windows editors add.
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError as exc:
        raise RecordingError(f"Recording not found: {path}") from exc
    except UnicodeDecodeError as exc:
        raise RecordingError(f"{path} is not UTF-8 text, so it cannot be a recording.") from exc
    except OSError as exc:
        raise RecordingError(f"Cannot read recording {path}: {exc}") from exc

    if not lines:
        raise RecordingError(f"{path} is empty.")

    header = _parse_line(path, 1, lines[0])

    if header.get("format") != FORMAT_NAME:
        raise RecordingError(f"{path} is not an AegisHand landmark recording.")

    if header.get("version") != FORMAT_VERSION:
        raise RecordingError(
            f"{path} uses recording version {header.get('version')}; this version reads {FORMAT_VERSION}."
        )

    for field_name in ("profile", "mode"):
        if not isinstance(header.get(field_name), str):
            raise RecordingError(f"{path} has no text '{field_name}' in its first line.")

    steps = []

    for number, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue

        try:
            steps.append(_step_from_json(_parse_line(path, number, line)))
        except KeyError as exc:
            raise RecordingError(f"{path}, line {number}: missing field {exc}.") from exc
        except (TypeError, ValueError) as exc:
            raise RecordingError(f"{path}, line {number}: {exc}") from exc

    return Recording(profile=header["profile"], mode=header["mode"], steps=tuple(steps))


def _parse_line(path: Path, number: int, line: str) -> dict[str, Any]:
    try:
        data = json.loads(line)
    except json.JSONDecodeError as exc:
        raise RecordingError(f"{path}, line {number} is not valid JSON.") from exc

    if not isinstance(data, dict):
        raise RecordingError(f"{path}, line {number} is not a JSON object.")

    return data


def _hand_to_json(hand: DetectedHand) -> dict[str, Any]:
    return {
        "handedness": hand.handedness,
        "confidence": round(hand.confidence, 4),
        "landmarks": [
            [round(point.x, DECIMALS), round(point.y, DECIMALS), round(point.z, DECIMALS)] for point in hand.landmarks
        ],
    }


def _step_from_json(data: dict[str, Any]) -> RecordedStep:
    hands = data["hands"]
    result = None

    if hands is not None:
        width, height = data["size"]
        result = HandTrackingResult(
            hands=tuple(_hand_from_json(hand) for hand in hands),
            frame_width=int(width),
            frame_height=int(height),
            timestamp=float(data["t"]),
        )

    return RecordedStep(time=float(data["t"]), result=result, key=int(data["key"]))


def _hand_from_json(data: dict[str, Any]) -> DetectedHand:
    points = data["landmarks"]

    if len(points) != LANDMARKS_PER_HAND:
        raise ValueError(f"a hand needs {LANDMARKS_PER_HAND} landmarks, found {len(points)}.")

    return DetectedHand(
        handedness=str(data["handedness"]),
        confidence=float(data["confidence"]),
        landmarks=tuple(
            NormalizedLandmark(index=index, x=float(x), y=float(y), z=float(z))
            for index, (x, y, z) in enumerate(points)
        ),
    )
