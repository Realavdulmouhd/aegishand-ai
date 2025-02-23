from __future__ import annotations

import io
import logging
import sys
from pathlib import Path

import main
import pytest
from main import run_replay
from rich.console import Console

from aegishand.configuration.settings_loader import load_settings
from aegishand.diagnostics.event_logger import DiagnosticEventLogger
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
    # One click over the 29/30 s between the first and last of 30 frames.
    assert "Triggers: 1 (62.1 per minute)" in output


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


@pytest.fixture
def quiet_main(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Keep main() from writing logs, and note each permission prompt (always refused)."""
    prompts: list[bool] = []

    def refuse() -> bool:
        prompts.append(True)
        return False

    monkeypatch.setattr(main, "ask_for_permission", refuse)
    monkeypatch.setattr(main, "build_logger", lambda **kwargs: logging.getLogger("test"))
    monkeypatch.setattr(main, "build_event_logger", lambda settings: DiagnosticEventLogger(enabled=False, log_path=""))
    return prompts


def test_refused_permission_leaves_no_recording_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quiet_main: list[bool]
) -> None:
    path = tmp_path / "session.jsonl"
    monkeypatch.setattr(sys, "argv", ["main.py", "--cursor", "--control", "--record", str(path)])

    assert main.main() == 1
    assert quiet_main == [True]
    assert not path.exists()


def test_existing_recording_file_is_refused_before_the_permission_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, quiet_main: list[bool]
) -> None:
    path = tmp_path / "session.jsonl"
    path.write_text("earlier recording")
    monkeypatch.setattr(sys, "argv", ["main.py", "--cursor", "--control", "--record", str(path)])

    assert main.main() == 1
    assert quiet_main == []
    assert path.read_text() == "earlier recording"


def test_replay_compares_confirmation_settings(tmp_path: Path) -> None:
    path = tmp_path / "session.jsonl"
    write_recording(path, frames=4)

    output = io.StringIO()
    code = run_replay(str(path), None, load_settings(), Console(file=output, width=120), confirm_frames=[2, 6])

    assert code == 0
    rows = [[cell.strip() for cell in line.split("│")[1:-1]] for line in output.getvalue().splitlines() if "│" in line]
    # Four frames of peace are enough at 2 frames and too few at 6.
    assert [[row[0], row[1], row[3]] for row in rows] == [["2", "1", "left_click 1"], ["6", "0", ""]]
