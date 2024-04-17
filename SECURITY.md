# Security

AegisHand AI can issue operating system commands after user permission. For testing, start in preview mode and avoid running the application with elevated privileges.

## Boundaries

Camera processing is local. No code path uploads frames, writes camera images to disk, records credentials or captures keystrokes.

Desktop control requires explicit permission: `--cursor --control` and the typed phrase. Until then, PyAutoGUI is not imported. Emergency stop, active mode checks, multi-frame gesture confirmation, cooldowns, safe mode and PyAutoGUI fail-safe behavior are important protections. They are experimental and must be tested under real operating conditions, including loss of tracking or window focus.

## Local files

- `logs/aegishand.log` and `logs/events.jsonl` record what the application did: start and stop, permission decisions, mode changes, and each change of dispatched action with its gesture, mode and profile. Each file rolls over at about 1 MB and keeps three older copies. The event log replaces fields named exactly `frame`, `image`, `raw_image`, `camera_frame`, `password`, `token`, `secret` or `credential` with `[removed]`.
- A gesture model is loaded with joblib, which can run code stored in the file. The runtime does not load models today. If you use `MLGestureRecognizer`, load only models you trained yourself, and keep `models/` writable only by you.

Do not commit local landmark datasets, webcam captures, trained models, diagnostic logs, calibration records or credentials.

## Reporting a problem

Please contact the maintainer privately through [GitHub](https://github.com/Realavdulmouhd) for vulnerabilities or unsafe desktop-control behavior. Do not include private user data or malicious reproduction steps in public issues.

The repository is under active development. It has not undergone an independent security audit.
