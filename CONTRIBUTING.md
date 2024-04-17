# Contributing

Good contributions to AegisHand AI make the interaction more reliable, predictable or easier to understand. Adding gestures is less important than proving that the existing ones behave safely.

## Before changing code

Read the README, `docs/architecture.md` and the module you plan to change. Keep capture, recognition, intent resolution, safety decisions and desktop execution separate.

A recognizer must not call PyAutoGUI. New desktop actions must respect explicit permission, the active mode, emergency stop, safe mode and cooldowns. Add a new action name to `src/aegishand/control/actions.py`, and to `ONCE_PER_HOLD_ACTIONS` if holding the gesture should not repeat it.

Tests must not open a camera, show a window or import PyAutoGUI. Use the fakes in `tests/fakes.py`.

Work in a focused branch, add tests when possible, and document hardware-specific behavior rather than assuming it works everywhere.

## Checks

```powershell
python -m pytest
ruff check .
mypy src/aegishand
python tools\health_check.py
```

Explain the behavior you tested and what remains unverified. Do not commit credentials, raw images, local feature datasets or runtime logs.

When updating the documentation, write in your own technical voice and distinguish completed work from future plans.
