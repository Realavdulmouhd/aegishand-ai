from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DiagnosticEvent:
    event_type: str
    message: str
    data: dict[str, Any]
    timestamp: float


DEFAULT_MAX_BYTES = 1_000_000
DEFAULT_BACKUP_COUNT = 3


class DiagnosticEventLogger:
    """
    Appends one JSON object per line to a local file.

    When the file would pass ``max_bytes`` it is renamed to ``.1`` (older
    copies shift to ``.2`` and so on) and a new file is started, so at most
    ``backup_count + 1`` files are kept.
    """

    def __init__(
        self,
        enabled: bool,
        log_path: str,
        max_bytes: int = DEFAULT_MAX_BYTES,
        backup_count: int = DEFAULT_BACKUP_COUNT,
    ) -> None:
        self.enabled = enabled
        self.log_path = Path(log_path)
        self.max_bytes = max_bytes
        self.backup_count = backup_count

        if self.enabled:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event_type: str, message: str, **data: Any) -> None:
        if not self.enabled:
            return

        event = DiagnosticEvent(
            event_type=event_type,
            message=message,
            data=_clean_data(data),
            timestamp=time.time(),
        )

        line = json.dumps(asdict(event), ensure_ascii=False) + "\n"
        self._rotate_if_needed(len(line.encode("utf-8")))

        with self.log_path.open("a", encoding="utf-8") as file:
            file.write(line)

    def _rotate_if_needed(self, incoming_bytes: int) -> None:
        if self.max_bytes <= 0 or not self.log_path.exists():
            return

        if self.log_path.stat().st_size + incoming_bytes <= self.max_bytes:
            return

        if self.backup_count <= 0:
            self.log_path.unlink()
            return

        oldest = self.log_path.with_name(f"{self.log_path.name}.{self.backup_count}")
        oldest.unlink(missing_ok=True)

        for index in range(self.backup_count - 1, 0, -1):
            source = self.log_path.with_name(f"{self.log_path.name}.{index}")

            if source.exists():
                source.rename(self.log_path.with_name(f"{self.log_path.name}.{index + 1}"))

        self.log_path.rename(self.log_path.with_name(f"{self.log_path.name}.1"))


def _clean_data(data: dict[str, Any]) -> dict[str, Any]:
    safe: dict[str, Any] = {}

    blocked_keys = {
        "frame",
        "image",
        "raw_image",
        "camera_frame",
        "password",
        "token",
        "secret",
        "credential",
    }

    for key, value in data.items():
        normalized_key = key.lower()

        if normalized_key in blocked_keys:
            safe[key] = "[removed]"
            continue

        if isinstance(value, (str, int, float, bool)) or value is None:
            safe[key] = value
        else:
            safe[key] = str(value)

    return safe
