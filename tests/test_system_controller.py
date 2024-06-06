from aegishand.control.system_controller import (
    SystemController,
    SystemControllerConfig,
)


def make_config() -> SystemControllerConfig:
    return SystemControllerConfig(
        volume_step=5,
        brightness_step=8,
        allow_media_keys=True,
        allow_brightness_control=True,
    )


def test_system_controller_previews_volume_without_desktop_control() -> None:
    controller = SystemController(
        config=make_config(),
        desktop_control_enabled=False,
    )

    result = controller.volume_up()

    assert result.executed is False
    assert "previewed" in result.message.lower()


def test_system_controller_previews_media_without_desktop_control() -> None:
    controller = SystemController(
        config=make_config(),
        desktop_control_enabled=False,
    )

    result = controller.play_pause()

    assert result.executed is False
    assert "previewed" in result.message.lower()


def test_system_controller_previews_brightness_without_desktop_control() -> None:
    controller = SystemController(
        config=make_config(),
        desktop_control_enabled=False,
    )

    result = controller.brightness_up()

    assert result.executed is False
    assert "previewed" in result.message.lower()


def test_system_controller_turns_on_pyautogui_failsafe(monkeypatch) -> None:
    import sys
    import types

    fake = types.ModuleType("pyautogui")
    fake.FAILSAFE = False
    fake.PAUSE = 0.1
    monkeypatch.setitem(sys.modules, "pyautogui", fake)

    SystemController(config=make_config(), desktop_control_enabled=True)

    assert fake.FAILSAFE is True


def test_failsafe_during_key_press_is_reported_as_controller_error(monkeypatch) -> None:
    import sys
    import types

    import pytest

    from aegishand.control.system_controller import SystemControllerError

    class FailSafe(Exception):
        pass

    def press(*args: object) -> None:
        raise FailSafe("corner")

    fake = types.ModuleType("pyautogui")
    fake.FailSafeException = FailSafe
    fake.press = press
    monkeypatch.setitem(sys.modules, "pyautogui", fake)
    controller = SystemController(config=make_config(), desktop_control_enabled=True)

    with pytest.raises(SystemControllerError, match="fail-safe"):
        controller.play_pause()
