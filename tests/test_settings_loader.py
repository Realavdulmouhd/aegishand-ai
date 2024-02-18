from pathlib import Path

from aegishand.configuration.settings_loader import load_settings


def test_settings_loader_reads_main_config() -> None:
    settings_path = Path("config/settings.yaml")

    settings = load_settings(settings_path)

    assert settings.app.name == "AegisHand AI"
    assert settings.runtime.safe_mode is True
    assert settings.control.enabled_on_startup is False
    assert settings.system_control.volume_step > 0
    assert settings.profiles.default_profile == "default"

import pytest

from aegishand.configuration.settings_loader import SettingsError


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "settings.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_quoted_false_is_rejected_for_safety_flags(tmp_path: Path) -> None:
    path = _write(tmp_path, 'runtime:\n  require_control_permission: "false"\n')

    with pytest.raises(SettingsError, match="require_control_permission"):
        load_settings(path)


def test_boolean_is_rejected_where_a_number_is_expected(tmp_path: Path) -> None:
    path = _write(tmp_path, "camera:\n  index: true\n")

    with pytest.raises(SettingsError, match="index"):
        load_settings(path)


def test_integer_is_accepted_for_float_fields(tmp_path: Path) -> None:
    path = _write(tmp_path, "safety:\n  action_cooldown_seconds: 1\n")

    settings = load_settings(path)

    assert settings.safety.action_cooldown_seconds == 1.0
    assert isinstance(settings.safety.action_cooldown_seconds, float)


def test_data_collection_section_is_read_at_top_level() -> None:
    import yaml

    raw = yaml.safe_load(Path("config/settings.yaml").read_text(encoding="utf-8"))

    assert "data_collection" in raw
    assert "data_collection" not in raw["logging"]


def test_gesture_confirmation_and_camera_timeout_settings() -> None:
    settings = load_settings(Path("config/settings.yaml"))

    assert settings.safety.gesture_confirm_frames == 3
    assert settings.safety.camera_timeout_seconds == 3.0


def test_gesture_confirm_frames_must_be_positive(tmp_path: Path) -> None:
    path = _write(tmp_path, "safety:\n  gesture_confirm_frames: 0\n")

    with pytest.raises(SettingsError, match="gesture_confirm_frames"):
        load_settings(path)
