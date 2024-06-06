from pathlib import Path

import pytest

from aegishand.profiles.profile_manager import ProfileError, ProfileManager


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
