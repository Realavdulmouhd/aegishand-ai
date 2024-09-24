from __future__ import annotations

import io
from pathlib import Path

from main import run_replay
from rich.console import Console

from aegishand.configuration.settings_loader import load_settings
from aegishand.runtime.recording import SessionRecorder
from aegishand.vision.hand_tracker import HandTrackingResult
from fakes import make_posed_hand

PEACE = make_posed_hand(thumb=False, index=True, middle=True, ring=False, pinky=False)


def write_recording(path: Path, frames: int, profile: str = "default") -> None:
    result = HandTrackingResult(hands=(PEACE,), frame_width=640, frame_height=480, timestamp=0.0)  # type: ignore[arg-type]

    with SessionRecorder(path, profile=profile, mode="mouse") as recorder:
        for number in range(frames):
            recorder.record(number / 30, result, -1)


def run(path: Path, profile: str | None = None) -> tuple[int, str]:
    output = io.StringIO()
    code = run_replay(str(path), profile, load_settings(), Console(file=output, width=120))
    return code, output.getvalue()


def test_replay_prints_what_would_have_reached_the_desktop(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_recording(path, frames=30)

    code, output = run(path)

    assert code == 0
    assert "left_click" in output
    assert "30 passes" in output


def test_replay_can_use_another_profile(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_recording(path, frames=30)

    # The accessibility profile does not click in mouse mode.
    code, output = run(path, profile="accessibility")

    assert code == 0
    assert "left_click" not in output
    assert "accessibility" in output


def test_replay_of_a_broken_file_reports_an_error(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text("not json\n")

    code, output = run(path)

    assert code == 1
    assert "not valid JSON" in output
