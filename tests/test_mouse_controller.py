import sys
import types

import pytest

from aegishand.control.mouse_controller import (
    CursorControllerConfig,
    CursorPosition,
    CursorSmoother,
    MouseController,
    MouseControllerError,
    map_normalized_to_screen,
)


def make_config(**overrides: object) -> CursorControllerConfig:
    values: dict[str, object] = {
        "screen_width": 1920,
        "screen_height": 1080,
        "smoothing_factor": 1.0,
        "dead_zone_pixels": 0,
        "edge_protection_pixels": 0,
        "mirror_cursor": False,
    }
    values.update(overrides)
    return CursorControllerConfig(**values)  # type: ignore[arg-type]


def test_normalized_point_maps_to_screen_pixels() -> None:
    assert map_normalized_to_screen(0.5, 0.25, make_config()) == CursorPosition(x=960, y=270)


def test_mirroring_flips_the_horizontal_axis() -> None:
    assert map_normalized_to_screen(0.25, 0.5, make_config(mirror_cursor=True)).x == 1440


def test_edge_protection_keeps_the_cursor_away_from_screen_corners() -> None:
    position = map_normalized_to_screen(0.0, 1.0, make_config(edge_protection_pixels=24))

    assert position == CursorPosition(x=24, y=1080 - 24 - 1)


def test_smoother_ignores_moves_inside_the_dead_zone() -> None:
    smoother = CursorSmoother(smoothing_factor=0.5, dead_zone_pixels=10)
    smoother.update(CursorPosition(100, 100))

    assert smoother.update(CursorPosition(105, 105)) == CursorPosition(100, 100)
    assert smoother.update(CursorPosition(200, 100)) == CursorPosition(150, 100)


def test_invalid_smoothing_factor_is_rejected() -> None:
    with pytest.raises(MouseControllerError):
        make_config(smoothing_factor=0.0).validate()


def test_preview_mode_never_imports_pyautogui(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "pyautogui", None)  # any import would raise
    controller = MouseController(config=make_config(), desktop_control_enabled=False)

    controller.move_to(0.5, 0.5)

    assert controller.left_click() is False
    assert controller.start_drag() is True
    assert controller.end_drag() is True
    assert controller.scroll(3) is False


class _FakeFailSafe(Exception):
    pass


def _fake_pyautogui(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    fake = types.ModuleType("pyautogui")
    fake.FailSafeException = _FakeFailSafe
    fake.FAILSAFE = True
    fake.PAUSE = 0.1
    fake.in_corner = False
    fake.calls = []

    def guarded(name):
        def call(*args, **kwargs):
            if fake.FAILSAFE and fake.in_corner:
                raise _FakeFailSafe("corner")
            fake.calls.append(name)

        return call

    for name in ("moveTo", "click", "mouseDown", "mouseUp", "scroll"):
        setattr(fake, name, guarded(name))
    fake.size = lambda: (1920, 1080)
    monkeypatch.setitem(sys.modules, "pyautogui", fake)
    return fake


def _controller() -> MouseController:
    return MouseController(config=make_config(), desktop_control_enabled=True)


def test_failsafe_during_drag_still_releases_the_button(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_pyautogui(monkeypatch)
    controller = _controller()
    controller.start_drag()
    fake.in_corner = True

    controller.end_drag()

    assert fake.calls[-1] == "mouseUp"
    assert fake.FAILSAFE is True


def test_failsafe_is_reported_as_controller_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = _fake_pyautogui(monkeypatch)
    controller = _controller()
    fake.in_corner = True

    with pytest.raises(MouseControllerError, match="fail-safe"):
        controller.move_to(0.5, 0.5)
