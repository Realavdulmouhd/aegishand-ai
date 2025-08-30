# AegisHand AI

**Your hand proposes the command. The system decides whether it is safe to execute.**

I began working on AegisHand AI in 2024 while studying cybersecurity at Bayero University Kano (BUK), Nigeria. My growing interest in software engineering pushed me toward a question that seemed simple at first: could I interact with my computer naturally, using only my hand and a webcam?

The first challenge was recognizing hand movements. The harder problem came afterward. A camera can misread a gesture, a hand can briefly leave the frame, and a single unintended click can be enough to ruin the experience. I became more interested in the decisions between recognition and execution than in adding another flashy gesture.

That is what AegisHand AI is about today: hand-based computer interaction built around user permission, predictable behavior and visible safety decisions.

The work continued as my academic path moved beyond BUK and I pursued software engineering studies abroad. I have kept developing it where computer vision, cybersecurity, accessibility and human-computer interaction meet.

## The idea that changed the project

A basic gesture controller asks: *Which gesture should perform a click?*

AegisHand AI asks a different question: *When is there enough evidence that the user intends to click, and should the computer allow it?*

## How a gesture becomes an action

This is the path the running application takes today, frame by frame:

```text
Camera frame                      camera/camera_stream.py
    |
Hand landmarks (MediaPipe)        vision/hand_tracker.py
    |
Gesture for this frame            gestures/rule_based_recognizer.py, two_hand_recognizer.py
    |
Confirmed over several frames     gestures/gesture_gate.py
    |
Action from the active profile    profiles/profile_manager.py, config/gestures.yaml
    |
Confidence, once-per-hold rule,   control/action_dispatcher.py
safety checks, cooldown           safety/safety_manager.py, config/action_policies.yaml
    |
Desktop action or preview         control/mouse_controller.py, system_controller.py
    |
Event log and HUD                 diagnostics/event_logger.py, ui/hud.py
```

`runtime/gesture_runtime.py` ties these together. Each step can say no:

- A new gesture must be seen in 3 consecutive frames before it can act (`safety.gesture_confirm_frames`). Losing the hand, and any gesture that pauses control in the current mode, take effect on the first frame. A two-hand zoom mapped to a presentation zoom also acts at once, because the recognizer already measures it across two frames. If the hand drops out for 1 or 2 frames and returns with the same gesture, that gesture carries on without a new wait.
- A gesture does only what the active profile maps for the current mode. An unmapped gesture does nothing, except that a fist or the two-hand lock pauses even in a mode the profile leaves out, or when the profile maps it to nothing. While a new gesture is being confirmed, the HUD shows "Confirming ...".
- Clicks, media keys, slide controls and security actions fire once per gesture hold. They fire again after you change gesture or the hand is out of view for 3 frames. Switching mode while holding a gesture does not fire it in the new mode. An attempt blocked by the action's cooldown still counts as the one for that hold. Volume and brightness steps repeat under a cooldown.
- The safety manager blocks every desktop action after an emergency stop, while control is paused and until permission is granted, and, in safe mode, any action marked `risk: high` in `config/action_policies.yaml`. Only `security_lock` is marked high. Air drawing and clearing the canvas only affect the preview window. They need no permission, but they stop while control is paused and after an emergency stop.
- PyAutoGUI is imported only after you start with `--cursor --control` and type the permission phrase. Without that, cursor targets and actions are only previewed.

A held mouse button is released when the hand leaves the frame, the camera stops sending frames, you change mode, pause, trigger the emergency stop, close the window or the loop fails with an error. If the PyAutoGUI fail-safe corner stops control during a drag, the release is retried once with the fail-safe check turned off for that one call.

These rules are checked by automated tests with simulated hands, cameras and controllers. They have not been measured on real hardware; see [What the tests do not show](#what-the-tests-do-not-show).

A separate set of modules under `core/`, `intent/`, `interaction/`, `sandbox/` and `calibration/`, plus `safety/safety_gate.py` and `gestures/gesture_stabilizer.py`, sketches a more formal intent-first design. They have their own tests but are not on the live path above.

## What is in the codebase

| Area | Current implementation |
| --- | --- |
| Vision | OpenCV webcam capture and MediaPipe hand landmarks |
| Recognition | Rule-based single-hand and two-hand gestures; a landmark feature extractor and an optional classifier wrapper (not wired into the runtime) |
| Interaction | Cursor movement, clicks, drag, scroll, modes and profiles |
| System controls | Media keys, volume, supported brightness controls, presentation shortcuts, workstation lock (Windows, macOS) |
| Visual tools | Hand skeleton HUD, local air drawing |
| Safety | Explicit desktop-control permission, multi-frame gesture confirmation, once-per-hold discrete actions, pause, emergency stop, camera-loss stop, risk-based safe mode, PyAutoGUI fail-safe corner, cooldowns |
| User interface | Terminal start-up summary and an OpenCV preview window with the HUD |
| Diagnostics | Local JSON-lines event log and application log, both size-capped; landmark recording and replay; health check script |
| Research work (experimental) | Typed runtime events, gesture stabilization, intent resolution, safety gate, calibration and interaction grammar foundations |

This is an experimental Windows-first application. Hardware support, focus behavior, lighting and recognition quality affect results. An implemented module is not the same thing as a validated real-world capability.

## Run it locally

Start in the repository directory with Python and PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

Python 3.11 is a suggested starting point. Use a version supported by the MediaPipe release in your environment. With no options, `python main.py` prints the loaded configuration and exits.

### Inspect before controlling

```powershell
python main.py --camera
python main.py --hands
python main.py --cursor
```

`--camera` shows the raw webcam image. `--hands` adds hand tracking and the HUD. `--cursor` runs the full gesture runtime in preview mode: it shows where the cursor would go and what each gesture would do, but it never imports PyAutoGUI, so it cannot move the mouse or press keys. Only one of these options can be used at a time.

### Permit desktop control

```powershell
python main.py --cursor --control
```

The application asks you to type `ENABLE AEGISHAND CONTROL` before allowing real actions. Anything else, or closing the input, leaves control off. `--control` is rejected without `--cursor`. Keep the preview window visible, test with non-sensitive applications, and avoid running the program as administrator.

### Keys in the preview window

| Key | Effect |
| --- | --- |
| `E` | Emergency stop. Blocks all desktop actions until you restart. |
| `P` | Pause or resume. Resuming turns desktop control back on only if permission was granted, or if `runtime.require_control_permission` is off in `config/settings.yaml`. A pause also stops air drawing. After an emergency stop, `P` does nothing. |
| `M` | Next mode |
| `1`–`7` | Mouse, scroll, media, volume, presentation, drawing, developer demo |
| `C` | Clear the drawing canvas, except while paused or after an emergency stop |
| `Q` or `Esc` | Close |

Keys keep working while the camera is not delivering frames. If no frame arrives for 3 seconds (`safety.camera_timeout_seconds`), the runtime stops with an error. Keyboard shortcuts depend on window focus and are not a substitute for independent system-wide emergency controls. The PyAutoGUI fail-safe corner must remain enabled.

### Record and replay a session

```powershell
python main.py --cursor --record recordings\session.jsonl
python main.py --replay recordings\session.jsonl
```

`--record` works with `--hands` or `--cursor`. For each pass of the runtime loop, including passes where the camera gave no frame, it saves the time, the 21 landmarks of each tracked hand, and any key from the table above that you pressed. It saves no camera images and no other keys, and it will not overwrite a file that already exists.

`--replay` runs a recording through the same recognizers, gesture confirmation, profile, safety checks and cooldowns as a live run, with the current files in `config/`. It treats control as granted, but it opens no camera or window and never imports PyAutoGUI. It prints which actions would have reached the desktop, and when; with `--confirm-frames` it prints a comparison table instead. Use it to compare settings such as `safety.gesture_confirm_frames` on the same movement, or add `--profile` to try another profile.

The summary also counts triggers. Each click, drag start, media key, slide control or lock is one trigger. A run of scroll, volume or brightness steps is one trigger until it pauses for more than a second. Cursor moves and button releases are not counted, so this measure does not show a cursor that drifts. To measure false triggers on your own setup, record a few minutes of ordinary hand movement with no intent to control anything, such as talking or reaching for the keyboard in view of the camera. Every trigger in its replay is a false trigger for that recording and those settings. No such figure has been measured for this project yet.

To tune `safety.gesture_confirm_frames`, compare settings on the same recordings:

```powershell
python main.py --replay recordings\no-intent.jsonl --confirm-frames 1,2,3,4,5
python main.py --replay recordings\intended-clicks.jsonl --confirm-frames 1,2,3,4,5
```

The table gives the triggers for each setting, by action. A higher setting usually gives fewer accidental triggers and reacts later. Choose the lowest setting with no triggers in the first recording that still triggers each action you meant in the second.

Replay repeats the decisions made from the recorded landmarks. It does not run MediaPipe again, so it cannot show how another camera or different lighting would change tracking.

A recording describes the shape and movement of your hand. `recordings/` is listed in `.gitignore`; keep recordings out of public repositories.

## Profiles change the interaction

Gesture mappings live in `config/gestures.yaml`. The project includes default, media, accessibility and developer profiles. Modes separate interactions such as mouse navigation, scrolling, presentations, drawing and media. The HUD shows what each gesture does in the current mode of the active profile.

```powershell
python main.py --cursor --profile accessibility
python main.py --cursor --profile media
```

The accessibility profile maps fewer gestures. In mouse mode it moves the cursor and scrolls, and it does not drag. It clicks by dwell instead: point and hold still, and once the cursor has stayed within 30 pixels for 1.2 seconds, AegisHand sends one left click. To click again on the same spot, move the cursor more than 30 pixels from where it clicked and rest again; the HUD says so. Lowering the hand for a few frames, pausing or changing gesture for a moment also frees the spot. The HUD counts down the time left. A pause, an emergency stop, a lost hand or any other gesture starts the wait again, even while that gesture is still being confirmed. So does a single misread frame, which means a shaky or poorly lit hand may not click at all. The click goes through the same permission, safe-mode and policy checks as any other click. One difference: a dwell click held back by the click cooldown waits for it and then clicks, instead of using up the rest.

The dwell values sit under `dwell_click` in `config/gestures.yaml`. They are starting values and have not been tuned with real users or cameras. Replay tests cover resting, moving, pausing and losing the hand. That is a useful beginning, not proof of accessibility for users with tremors or limited mobility. Calibration and usability studies need dedicated evaluation.

## Configuration

`config/settings.yaml` holds camera, tracking, control, safety and logging settings. Values are type-checked when loaded; a quoted `"false"` is rejected instead of being read as true. Settings that the current runtime does not read are marked in the file.

`config/action_policies.yaml` gives actions a risk level (`low`, `medium` or `high`). With `runtime.safe_mode: true`, actions marked `high` are blocked.

## Optional machine learning

The base system does not require a trained model. `gestures/feature_extractor.py` turns 21 hand landmarks into 68 numbers, and `gestures/ml_recognizer.py` can classify them with a scikit-learn model saved by joblib. The runtime does not use the classifier yet, and this repository has no data collector, training command or `--ml` option.

Landmark features can still reveal personal characteristics, so local datasets are excluded from the public repository. A joblib model file can run code when loaded, so only load models you trained yourself.

A random split of adjacent webcam frames can overstate performance. I will not report a recognition accuracy figure without an independent evaluation protocol.

## A few rules I refuse to compromise

**Recognition is not authorization.** A recognizer proposes what it sees; it does not call PyAutoGUI.

**Control must be obvious.** A user should know whether the program is only observing or is permitted to affect the desktop.

**Privacy is a design constraint.** Webcam processing is local. The project does not upload frames or collect credentials, and no code path writes camera images to disk. Logs and saved datasets still require care.

**An emergency exit matters more than a clever gesture.** Safety mechanisms need real hardware tests, especially when tracking drops, the window loses focus or OS automation fails.

**A green test run is not a usability study.** Automated tests verify specified behavior. They cannot establish false-trigger rates, emergency-stop response times or long-session comfort on their own.

Further details are in [`docs/architecture.md`](docs/architecture.md) and [`SECURITY.md`](SECURITY.md).

## Verify the build

```powershell
python -m pytest
python tools\health_check.py
```

Do not assume either command passes on a fresh checkout until the current commit has been tested. The health check confirms that the expected files exist and that the settings, gesture profiles and action policies load. It does not change any files, and it does not measure recognition reliability.

For development, install the checkers as well:

```powershell
python -m pip install ruff mypy
ruff check .
mypy src/aegishand
```

GitHub Actions runs ruff, mypy, the tests and the health check on Ubuntu with Python 3.11 and 3.12, and installs `requirements.txt` and runs the tests on Windows.

### What the tests do not show

The tests use simulated hands, cameras, windows and controllers. None of them opens a camera, shows a window or imports PyAutoGUI. They do not show how often real gestures are misread, how quickly the emergency stop takes effect on a real desktop, or how the system behaves on hardware other than what you test it on.

## Where the code lives

```text
config/                   Settings, gesture profiles and action risk levels
src/aegishand/
  camera/                 Camera input
  vision/                 Landmarks and geometry
  gestures/               Rule-based recognition, multi-frame confirmation, optional ML
  modes/                  Interaction mode selection
  profiles/               Gesture-to-action mapping per profile and mode
  safety/                 Permission, emergency stop, safe mode and cooldowns
  control/                Action names, dispatcher, mouse and OS action interfaces
  runtime/                Per-frame session, main loop, landmark recording and replay
  ui/                     Preview window and on-camera HUD
  drawing/                Local air canvas
  configuration/          Settings loader and config builders
  diagnostics/            Local logs
  startup.py              Command-line options and the permission prompt
tests/                    Automated checks
tools/                    Project verification script
docs/                     Design notes
```

The `core/`, `intent/`, `interaction/`, `sandbox/` and `calibration/` folders hold experimental foundation work that is not yet wired into the active runtime. `IntentResolver` reads its gesture mappings from the active profile, the same way the live dispatcher does.

## What still needs engineering attention

My priority is no longer adding the largest number of gestures. It is proving that the existing ones can be trusted.

Next work includes measuring false triggers and emergency-stop timing on real hardware, tuning gesture confirmation across users and cameras, routing every control path through the intent-first design, calibration, structured performance metrics, reliable sandbox demonstrations and independent accessibility testing.

The long-term goal is a reusable hand interaction system that developers can understand and extend without weakening its safety boundary.

## License

MIT. See [`LICENSE`](LICENSE).

## About me

I'm **Abdurrahman Suleiman**, also known as [Realavdulmouhd](https://github.com/Realavdulmouhd). My route into this project began with cybersecurity studies at BUK Kano in 2024 and a strong interest in software engineering. I have continued the work while studying abroad.

AegisHand AI reflects the kind of engineering I want to keep doing: systems that are interesting to build, but more importantly, understandable, testable and respectful of the person using them.

**Status:** Active development. Experimental software, not a certified assistive technology or a production security control.
