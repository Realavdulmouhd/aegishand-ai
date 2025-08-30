from __future__ import annotations

import pytest

from aegishand.control.dwell_click import DwellClicker
from aegishand.control.mouse_controller import CursorPosition
from aegishand.profiles.profile_manager import DwellClickSettings

SETTINGS = DwellClickSettings(seconds=1.0, radius_pixels=30)
HOME = CursorPosition(x=500, y=400)
Steps = list[tuple[float, CursorPosition]]


def feed(clicker: DwellClicker, points: Steps) -> list[float]:
    """Times at which the clicker said to click."""
    return [now for now, point in points if clicker.update(point, now, SETTINGS)]


def still(start: float, end: float, point: CursorPosition = HOME, step: float = 0.25) -> Steps:
    # Quarter seconds add up exactly in binary, so the expected times are exact.
    count = round((end - start) / step)
    return [(start + i * step, point) for i in range(count + 1)]


def test_a_still_cursor_clicks_once_after_the_dwell_time() -> None:
    assert feed(DwellClicker(), still(0.0, 3.0)) == [1.0]


def test_small_movement_inside_the_radius_still_counts_as_still() -> None:
    wobble = [(i * 0.25, CursorPosition(x=500 + (i % 3) * 10, y=400 - (i % 2) * 10)) for i in range(8)]

    assert feed(DwellClicker(), wobble) == [1.0]


def test_leaving_the_radius_starts_the_wait_again() -> None:
    away = CursorPosition(x=600, y=400)
    times = feed(DwellClicker(), still(0.0, 0.75) + still(1.0, 2.5, away))

    assert times == [2.0]


def test_it_clicks_again_only_after_moving_away_and_resting() -> None:
    away = CursorPosition(x=600, y=400)
    times = feed(DwellClicker(), still(0.0, 1.5) + still(1.75, 3.0, away) + still(3.25, 4.5))

    assert times == [1.0, 2.75, 4.25]


def test_reset_forgets_the_time_already_spent_still() -> None:
    clicker = DwellClicker()
    feed(clicker, still(0.0, 0.75))
    clicker.reset()

    assert feed(clicker, still(1.0, 1.5)) == []
    assert feed(clicker, still(1.75, 2.0)) == [2.0]


def test_remaining_seconds_counts_down_and_is_none_when_idle() -> None:
    clicker = DwellClicker()

    assert clicker.remaining_seconds(0.0, SETTINGS) is None

    clicker.update(HOME, 0.0, SETTINGS)

    assert clicker.remaining_seconds(0.4, SETTINGS) == pytest.approx(0.6)

    clicker.update(HOME, 1.0, SETTINGS)

    assert clicker.remaining_seconds(1.2, SETTINGS) is None


def test_after_a_click_a_reset_does_not_arm_the_same_spot_again() -> None:
    clicker = DwellClicker()
    feed(clicker, still(0.0, 1.0))
    clicker.reset()

    assert feed(clicker, still(1.25, 4.0)) == []


def test_a_nudge_just_past_where_the_cursor_first_stopped_does_not_click_again() -> None:
    # Stops at 500, drifts to the edge of the circle and clicks there, then moves 2 px on.
    edge = CursorPosition(x=529, y=400)
    nudged = CursorPosition(x=531, y=400)
    times = feed(DwellClicker(), still(0.0, 0.25) + still(0.5, 2.0, edge) + still(2.25, 5.0, nudged))

    assert times == [1.0]


def test_forgetting_the_click_lets_the_same_spot_click_again() -> None:
    clicker = DwellClicker()
    feed(clicker, still(0.0, 1.0))
    clicker.reset(forget_click=True)

    assert feed(clicker, still(1.25, 2.5)) == [2.25]


def test_waiting_for_the_cursor_to_leave_is_reported() -> None:
    clicker = DwellClicker()

    assert not clicker.waiting_to_leave

    feed(clicker, still(0.0, 1.0))

    assert clicker.waiting_to_leave


def test_retry_clicks_on_the_next_update_from_the_same_spot() -> None:
    clicker = DwellClicker()
    feed(clicker, still(0.0, 1.0))
    clicker.retry()

    assert feed(clicker, still(1.25, 1.25)) == [1.25]
