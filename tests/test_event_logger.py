import json
from pathlib import Path

from aegishand.diagnostics.event_logger import DiagnosticEventLogger


def test_event_logger_writes_jsonl(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    logger = DiagnosticEventLogger(enabled=True, log_path=str(log_path))

    logger.log(
        "test_event",
        "A safe event was logged.",
        gesture="open_palm",
        frame="should_not_be_saved",
    )

    lines = log_path.read_text(encoding="utf-8").splitlines()

    assert len(lines) == 1

    event = json.loads(lines[0])

    assert event["event_type"] == "test_event"
    assert event["data"]["gesture"] == "open_palm"
    assert event["data"]["frame"] == "[removed]"


def test_event_logger_respects_disabled_state(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    logger = DiagnosticEventLogger(enabled=False, log_path=str(log_path))

    logger.log("test_event", "This should not be written.")

    assert not log_path.exists()


def test_event_log_rotates_when_it_grows_too_large(tmp_path) -> None:
    log_path = tmp_path / "events.jsonl"
    logger = DiagnosticEventLogger(enabled=True, log_path=str(log_path), max_bytes=300, backup_count=2)

    for index in range(50):
        logger.log("action_dispatch", "Cursor moved.", index=index)

    files = sorted(path.name for path in tmp_path.iterdir())

    assert files == ["events.jsonl", "events.jsonl.1", "events.jsonl.2"]
    assert log_path.stat().st_size <= 300


def test_app_log_file_rotates(tmp_path) -> None:
    from logging.handlers import RotatingFileHandler

    from aegishand.diagnostics.app_logger import build_logger

    logger = build_logger("rotation-test", file_path=str(tmp_path / "app.log"))

    assert any(isinstance(handler, RotatingFileHandler) for handler in logger.handlers)
