from aegishand.ui.hud import wrap_hint


def test_short_hint_stays_on_one_line() -> None:
    assert wrap_hint("Mouse mode: index point: move cursor", 60) == ["Mouse mode: index point: move cursor"]


def test_long_hint_breaks_between_items() -> None:
    hint = "Mouse mode: a: one | b: two | c: three | d: four"

    assert wrap_hint(hint, 30) == ["Mouse mode: a: one | b: two", "c: three | d: four"]


def test_hint_longer_than_two_lines_is_marked_as_cut() -> None:
    hint = " | ".join(f"gesture {n}: action {n}" for n in range(10))

    lines = wrap_hint(hint, 40)

    assert len(lines) == 2
    assert lines[-1].endswith("...")
    assert all(len(line) <= 40 for line in lines)
