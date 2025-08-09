from pathlib import Path

import pytest

from aegishand.profiles.profile_manager import DwellClickSettings, ProfileError, ProfileManager


def test_profile_manager_loads_default_profile() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="default",
    )

    assert manager.active_profile_name == "default"
    assert "default" in manager.list_profiles()


def test_profile_manager_resolves_action() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="default",
    )

    action = manager.resolve_action(
        mode="mouse",
        gesture="peace",
    )

    assert action == "left_click"


def test_profile_manager_rejects_unknown_profile() -> None:
    with pytest.raises(ProfileError):
        ProfileManager.from_yaml(
            path=Path("config/gestures.yaml"),
            active_profile="unknown_profile",
        )


def test_profile_manager_can_switch_profile() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="default",
    )

    profile = manager.set_active_profile("media")

    assert profile.name == "media"
    assert manager.active_profile_name == "media"


def test_unmapped_gesture_does_nothing_in_drawing_mode() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="default",
    )

    assert manager.resolve_action(mode="drawing", gesture="peace") == "no_action"
    assert manager.resolve_action(mode="drawing", gesture="pinch") == "no_action"


def test_accessibility_profile_does_not_click() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="accessibility",
    )

    assert manager.resolve_action(mode="mouse", gesture="peace") == "no_action"
    assert manager.resolve_action(mode="mouse", gesture="three_fingers") == "no_action"
    assert manager.resolve_action(mode="mouse", gesture="pinch") == "no_action"


def test_mode_missing_from_profile_maps_no_desktop_actions() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="accessibility",
    )

    assert manager.resolve_action(mode="volume", gesture="index_point") == "no_action"
    assert manager.resolve_action(mode="volume", gesture="peace") == "no_action"


def test_stop_gestures_always_pause_when_unmapped() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="accessibility",
    )

    assert manager.resolve_action(mode="volume", gesture="fist") == "pause_control"
    assert manager.resolve_action(mode="volume", gesture="two_hand_lock") == "emergency_pause"


def test_profile_mapping_overrides_stop_gesture_default() -> None:
    manager = ProfileManager.from_yaml(
        path=Path("config/gestures.yaml"),
        active_profile="default",
    )

    assert manager.resolve_action(mode="drawing", gesture="two_hand_lock") == "clear_canvas"


def test_mode_hint_lists_only_mapped_gestures() -> None:
    manager = ProfileManager.from_yaml(path=Path("config/gestures.yaml"), active_profile="accessibility")

    hint = manager.active_profile.describe_mode("mouse")

    assert hint.startswith("Mouse mode:")
    assert "index point: move cursor" in hint
    assert "click" not in hint


def test_mode_hint_for_unmapped_mode_says_so() -> None:
    manager = ProfileManager.from_yaml(path=Path("config/gestures.yaml"), active_profile="accessibility")

    hint = manager.active_profile.describe_mode("volume")

    assert "no gestures" in hint.lower()
    assert "fist pauses" in hint.lower()


def write_profiles(tmp_path: Path, profile_body: str) -> Path:
    path = tmp_path / "gestures.yaml"
    path.write_text("profiles:\n  default:\n    default_mode: mouse\n" + profile_body, encoding="utf-8")
    return path


def test_accessibility_profile_turns_on_dwell_click() -> None:
    manager = ProfileManager.from_yaml(path="config/gestures.yaml", active_profile="accessibility")

    settings = manager.active_profile.dwell_click

    assert settings is not None
    assert settings.seconds > 0
    assert settings.radius_pixels > 0


def test_other_profiles_have_no_dwell_click() -> None:
    manager = ProfileManager.from_yaml(path="config/gestures.yaml")

    for name in manager.list_profiles():
        if name != "accessibility":
            assert manager.get_profile(name).dwell_click is None


def test_dwell_click_block_is_not_read_as_a_mode(tmp_path: Path) -> None:
    path = write_profiles(
        tmp_path,
        "    dwell_click:\n      seconds: 1.5\n      radius_pixels: 20\n"
        "    mouse:\n      index_point: move_cursor\n",
    )

    profile = ProfileManager.from_yaml(path=path).active_profile

    assert set(profile.modes) == {"mouse"}
    assert profile.dwell_click == DwellClickSettings(seconds=1.5, radius_pixels=20)


@pytest.mark.parametrize(
    "block",
    [
        "    dwell_click: yes\n",
        "    dwell_click:\n      seconds: 0\n      radius_pixels: 20\n",
        "    dwell_click:\n      seconds: 1\n      radius_pixels: -5\n",
        "    dwell_click:\n      seconds: soon\n      radius_pixels: 20\n",
        "    dwell_click:\n      radius_pixels: 20\n",
        "    dwell_click:\n      seconds: .nan\n      radius_pixels: 20\n",
        "    dwell_click:\n      seconds: yes\n      radius_pixels: 20\n",
        "    dwell_click:\n      seconds: 1\n      radius_pixels: .inf\n",
    ],
)
def test_a_bad_dwell_click_block_is_refused(tmp_path: Path, block: str) -> None:
    with pytest.raises(ProfileError, match="dwell_click"):
        ProfileManager.from_yaml(path=write_profiles(tmp_path, block))
