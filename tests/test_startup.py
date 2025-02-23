from __future__ import annotations

import io
from pathlib import Path

import pytest

from aegishand.configuration.builders import (
    build_safety_manager,
    build_system_controller_config,
)
from aegishand.configuration.settings_loader import load_settings
from aegishand.startup import PERMISSION_PHRASE, ask_for_permission, parse_args

SETTINGS = Path("config/settings.yaml")


def test_security_lock_setting_reaches_system_controller(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("system_control:\n  allow_security_lock: false\n", encoding="utf-8")

    config = build_system_controller_config(load_settings(path))

    assert config.allow_security_lock is False


def test_enabled_on_startup_cannot_skip_required_permission(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text(
        "runtime:\n  require_control_permission: true\ncontrol:\n  enabled_on_startup: true\n",
        encoding="utf-8",
    )

    safety = build_safety_manager(load_settings(path))

    assert safety.control_enabled is False
    assert safety.can_execute_action("left_click") is False


def test_control_flag_requires_cursor() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--control"])


def test_only_one_runtime_mode_at_a_time() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--camera", "--hands"])


def test_cursor_with_control_parses() -> None:
    args = parse_args(["--cursor", "--control", "--profile", "media"])

    assert args.cursor and args.control
    assert args.profile == "media"


def test_permission_requires_exact_phrase() -> None:
    assert ask_for_permission(io.StringIO(PERMISSION_PHRASE + "\n")) is True
    assert ask_for_permission(io.StringIO("enable aegishand control\n")) is False


def test_closed_input_counts_as_refusal() -> None:
    assert ask_for_permission(io.StringIO("")) is False


def test_record_works_with_hands_and_cursor() -> None:
    assert parse_args(["--hands", "--record", "session.jsonl"]).record == "session.jsonl"
    assert parse_args(["--cursor", "--record", "session.jsonl"]).record == "session.jsonl"


def test_record_needs_a_runtime_that_tracks_hands() -> None:
    with pytest.raises(SystemExit):
        parse_args(["--record", "session.jsonl"])

    with pytest.raises(SystemExit):
        parse_args(["--camera", "--record", "session.jsonl"])


def test_replay_runs_on_its_own() -> None:
    assert parse_args(["--replay", "session.jsonl"]).replay == "session.jsonl"

    with pytest.raises(SystemExit):
        parse_args(["--cursor", "--replay", "session.jsonl"])

    with pytest.raises(SystemExit):
        parse_args(["--replay", "session.jsonl", "--control"])


def test_confirm_frames_takes_a_list_with_replay() -> None:
    assert parse_args(["--replay", "s.jsonl", "--confirm-frames", "5,1,3,3"]).confirm_frames == [1, 3, 5]


def test_confirm_frames_needs_replay_and_sane_values() -> None:
    for argv in (
        ["--cursor", "--confirm-frames", "3"],
        ["--replay", "s.jsonl", "--confirm-frames", "0"],
        ["--replay", "s.jsonl", "--confirm-frames", "three"],
        ["--replay", "s.jsonl", "--confirm-frames", "31"],
    ):
        with pytest.raises(SystemExit):
            parse_args(argv)
