from __future__ import annotations

import json
from pathlib import Path

import pytest

from aegishand.runtime.recording import RecordingError, SessionRecorder, load_recording
from aegishand.vision.hand_tracker import DetectedHand, HandTrackingResult
from aegishand.vision.landmark_utils import NormalizedLandmark

NO_KEY = -1


def make_hand(x: float = 0.4, handedness: str = "Right") -> DetectedHand:
    return DetectedHand(
        handedness=handedness,
        confidence=0.93,
        landmarks=tuple(NormalizedLandmark(index=i, x=x, y=0.3 + i / 100, z=-0.01) for i in range(21)),
    )


def make_result(*hands: DetectedHand) -> HandTrackingResult:
    return HandTrackingResult(hands=hands, frame_width=640, frame_height=480, timestamp=12.0)


def record(path: Path, passes: list[tuple[float, HandTrackingResult | None, int]]) -> None:
    with SessionRecorder(path, profile="default", mode="mouse") as recorder:
        for timestamp, result, key in passes:
            recorder.record(timestamp, result, key)


def test_recording_round_trips_landmarks_keys_and_times(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(50.0, make_result(make_hand()), NO_KEY), (50.25, make_result(), ord("p"))])

    recording = load_recording(path)

    assert recording.profile == "default"
    assert recording.mode == "mouse"
    assert [step.time for step in recording.steps] == [0.0, 0.25]
    assert [step.key for step in recording.steps] == [NO_KEY, ord("p")]

    first = recording.steps[0].result
    assert first is not None
    assert (first.frame_width, first.frame_height) == (640, 480)
    hand = first.hands[0]
    assert hand.handedness == "Right"
    assert hand.confidence == pytest.approx(0.93)
    last = hand.landmarks[20]
    assert (last.index, last.x, last.z) == (20, 0.4, -0.01)
    assert last.y == pytest.approx(0.5)

    second = recording.steps[1].result
    assert second is not None and second.hands == ()


def test_pass_without_a_camera_frame_is_kept_as_missing(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(1.0, make_result(make_hand()), NO_KEY), (1.1, None, NO_KEY)])

    assert load_recording(path).steps[1].result is None


def test_recording_holds_only_landmarks_times_and_keys(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(0.0, make_result(make_hand(), make_hand(0.6, "Left")), NO_KEY), (0.1, None, ord("e"))])

    header, *lines = [json.loads(line) for line in path.read_text().splitlines()]

    assert set(header) == {"format", "version", "profile", "mode"}
    for line in lines:
        assert set(line) <= {"t", "key", "size", "hands"}
        for hand in line["hands"] or []:
            assert set(hand) == {"handedness", "confidence", "landmarks"}
            assert all(len(point) == 3 for point in hand["landmarks"])


def test_recorder_creates_missing_folders(tmp_path: Path) -> None:
    path = tmp_path / "recordings" / "today" / "session.jsonl"
    record(path, [(0.0, None, NO_KEY)])

    assert path.exists()


def test_loading_a_file_that_is_not_a_recording_fails(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    path.write_text('{"event_type": "app_started"}\n')

    with pytest.raises(RecordingError, match="not an AegisHand landmark recording"):
        load_recording(path)


def test_loading_a_newer_recording_version_fails(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text('{"format": "aegishand-landmarks", "version": 99, "profile": "default", "mode": "mouse"}\n')

    with pytest.raises(RecordingError, match="version 99"):
        load_recording(path)


def test_loading_a_hand_with_missing_landmarks_fails(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(0.0, make_result(make_hand()), NO_KEY)])
    header, line = path.read_text().splitlines()
    step = json.loads(line)
    step["hands"][0]["landmarks"] = step["hands"][0]["landmarks"][:5]
    path.write_text(header + "\n" + json.dumps(step) + "\n")

    with pytest.raises(RecordingError, match="line 2"):
        load_recording(path)


def test_loading_a_missing_file_fails_with_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(RecordingError, match="not found"):
        load_recording(tmp_path / "nothing.jsonl")


def test_write_failure_during_a_session_raises_a_recording_error(tmp_path: Path) -> None:
    class FullDisk:
        def write(self, text: str) -> int:
            raise OSError("No space left on device")

        def close(self) -> None:
            return None

    recorder = SessionRecorder(tmp_path / "session.jsonl", profile="default", mode="mouse")
    recorder._file.close()
    recorder._file = FullDisk()  # type: ignore[assignment]

    with pytest.raises(RecordingError, match="No space left"):
        recorder.record(0.0, None, NO_KEY)


def test_recorder_refuses_to_overwrite_an_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("keep me")

    with pytest.raises(RecordingError, match="already exists"):
        SessionRecorder(path, profile="default", mode="mouse")

    assert path.read_text() == "keep me"


def test_loading_a_binary_file_fails_with_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_bytes(b"\xff\xfe\x00binary")

    with pytest.raises(RecordingError, match="not UTF-8 text"):
        load_recording(path)


@pytest.mark.parametrize(
    ("fields", "missing"),
    [('"mode": "mouse"', "profile"), ('"profile": "default"', "mode"), ('"profile": 5, "mode": "mouse"', "profile")],
)
def test_loading_a_header_without_text_profile_or_mode_fails(tmp_path: Path, fields: str, missing: str) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text('{"format": "aegishand-landmarks", "version": 1, ' + fields + "}\n")

    with pytest.raises(RecordingError, match=f"has no text '{missing}'"):
        load_recording(path)


def test_recording_saved_with_a_byte_order_mark_loads(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(0.0, None, NO_KEY)])
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())

    assert len(load_recording(path).steps) == 1


def test_loading_a_step_with_a_missing_field_names_the_field(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    record(path, [(0.0, make_result(make_hand()), NO_KEY)])
    header, line = path.read_text().splitlines()
    step = json.loads(line)
    del step["size"]
    path.write_text(header + "\n" + json.dumps(step) + "\n")

    with pytest.raises(RecordingError, match="line 2: missing field 'size'"):
        load_recording(path)
