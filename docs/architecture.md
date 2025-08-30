# AegisHand AI architecture

AegisHand AI keeps gesture recognition and desktop control apart. A recognizer only reports what it sees. Whether anything happens on the desktop is decided later, by code that knows the active profile, the mode and the safety state.

## Live pipeline

```text
CameraStream ─▶ MediaPipeHandTracker ─▶ recognizers ─▶ GestureGate ─▶ ActionDispatcher ─▶ MouseController / SystemController
                                                                         │
                                                         ProfileManager, SafetyManager,
                                                         CooldownManager, ActionPolicy
```

`GestureSession` (`runtime/gesture_runtime.py`) runs this chain once per frame and draws the HUD. `run_session_loop` reads frames and keys and hands them to the session. The camera, the tracker and the window are passed in, so tests drive the loop with fakes and never touch a device.

### Modules

| Module | Responsibility |
| --- | --- |
| `camera/camera_stream.py` | Opens the webcam and returns frames. Owns nothing else. |
| `vision/hand_tracker.py` | Runs MediaPipe and returns 21 normalized landmarks per hand. |
| `gestures/finger_state.py`, `rule_based_recognizer.py` | Decide which fingers are extended and name a single-hand gesture. |
| `gestures/two_hand_recognizer.py` | Names two-hand gestures: lock, zoom in, zoom out. |
| `gestures/gesture_gate.py` | Confirms a new gesture only after N consecutive frames. Hand loss, gestures that pause in the current mode and mapped zoom events pass at once. The same gesture returning after a dropout of at most `hold_release_frames - 1` frames continues at once. |
| `profiles/profile_manager.py` | Maps (profile, mode, gesture) to an action from `config/gestures.yaml`. Unmapped gestures map to no action, except the stop gestures. Also reads a profile's optional `dwell_click` settings. |
| `control/actions.py` | The names of all actions and which of them fire once per hold. |
| `control/action_dispatcher.py` | Runs the checks below in order and calls a controller only if all pass. |
| `control/dwell_click.py` | Tells the dispatcher when a resting cursor should click. Knows nothing about the mouse or safety. |
| `safety/safety_manager.py` | Holds permission, pause, emergency stop and safe mode. |
| `safety/action_policy.py` | Reads risk levels from `config/action_policies.yaml`. |
| `safety/cooldown.py` | Per-action minimum time between runs. |
| `control/mouse_controller.py`, `system_controller.py` | The only code that imports PyAutoGUI, and only when desktop control was granted. |
| `ui/hud.py`, `ui/display.py` | Draw the status overlay and show the OpenCV window. |
| `runtime/recording.py` | Writes and reads landmark recordings: per loop pass, the time, the landmarks or a missing frame, and the key if the runtime uses it. |
| `runtime/replay.py` | Runs a recording through `GestureSession` with dry-run controllers and reports each call they received. |
| `diagnostics/` | Size-capped local logs. Fields with names such as `frame`, `image`, `password` or `token` are replaced with `[removed]`. |
| `configuration/` | Load and type-check settings; build each module's config. |
| `startup.py` | Command-line options and the permission prompt. |

### Checks for one gesture

The dispatcher works through these in order and stops at the first one that says no:

1. **Hand present.** Without a hand, continuous actions stop and a held drag is released. After `hold_release_frames` (3) frames without a hand, once-per-hold actions are re-armed.
2. **Profile mapping.** The active profile must map the gesture in the current mode.
3. **Pause gestures.** `pause_control` and `emergency_pause` run at once. They only reduce control. A fist or two-hand lock that a profile maps to nothing, or to `no_action`, still pauses.
4. **Confidence.** The gesture's confidence must be at least 0.70.
5. **Once per hold.** Discrete actions (clicks, media keys, slide controls, security actions, clearing the canvas) run on the first confirmed frame of a hold and not again until the gesture changes or the hand has been gone for `hold_release_frames`.
6. **Safety manager.** Emergency stop and pause block every desktop action. Without granted permission, desktop actions are blocked. In safe mode, actions marked `risk: high` are blocked.
7. **Cooldown.** Each action has a minimum interval. Volume and brightness repeat under it while the gesture is held. A discrete action blocked by its cooldown has used up its hold.
8. **Controller.** Without desktop permission the controllers return a preview result and never import PyAutoGUI.

Local actions (`draw_air`, `clear_canvas`) affect only the preview window. They skip steps 6 and 7 (permission, safe mode, the action policy and the cooldown), but the safety manager blocks them while control is paused and after an emergency stop. The `C` key is blocked at the same times. Pause is its own state, so a pause stops drawing in preview too. `security_pause` and `security_resume` change AegisHand's own state and skip step 6. Resume always ends a pause, but turns desktop control back on only with permission that was granted earlier.

Changing mode while a gesture is held does not fire that gesture's action in the new mode; the gesture has to change first.

### Dwell click

A profile with a `dwell_click` block (only `accessibility` today) also clicks when the cursor rests. Each frame that moves the cursor passes its position and the cooldown clock's time to `DwellClicker`. When the cursor has stayed within `radius_pixels` of where it stopped for `seconds`, the dispatcher runs `left_click` through the same path as a gesture click, so permission, safe mode, the action policy and the click cooldown all apply. It clicks once per rest, and the spot where it clicked cannot click again until the cursor has left the circle around it. The HUD then says to move away. Any frame that does not move the cursor (a pause, an emergency stop, a lost hand, another gesture, or a preview without permission) resets the wait. So does a frame where the recognizer already sees another gesture that the gate has not confirmed yet: `GestureSession` passes `settled=False` for it, and the cursor still follows the hand. A click held back only by its cooldown is tried again on the next frame; any other block uses up the rest. A reset only restarts the wait. The clicked spot stays used up for up to `hold_release_frames - 1` frames without a cursor move, so one bad frame cannot cause a second click in the same place; after `hold_release_frames` such frames in a row it is freed. One misread frame does restart the wait, which favours a missed click over an unwanted one. Because the time comes from the cooldown clock, replay uses the recorded time.

### Failure handling

- **Camera gives no frame.** The frame counts as hand loss: continuous actions stop and keys are still read. After `safety.camera_timeout_seconds` without a frame the loop raises `CameraStreamError`.
- **Error inside the loop.** A `finally` block releases any held mouse button before the error propagates.
- **PyAutoGUI fail-safe.** Calls that hit the fail-safe raise `MouseControllerError` or `SystemControllerError`, which `main.py` reports. Releasing a held button is retried once with the fail-safe check off for that call.
- **Mode change, pause, emergency stop.** Each releases a held mouse button and lifts the drawing pen.

## Recording and replay

`run_session_loop` can pass each pass to a recorder. The recorder receives only the tracking result, never the camera frame, so a recording cannot hold an image. Keys other than the runtime's own are written as no key.

Replay feeds the recorded steps back through the same loop. One object plays the camera, the tracker, the window and the clock, so frame order, missing frames, key presses and cooldown times all follow the recording. The safety manager starts with permission granted and the controllers only note what they were asked to do, so the report lists what a `--cursor --control` run would have sent to the desktop. The live loop and the replay share the recognizers, gate, dispatcher, safety manager and cooldowns; the controllers, HUD and air canvas differ. A test records a simulated session and checks that replay produces the same clicks.

## Experimental foundation modules not on the live path

`core/`, `intent/`, `interaction/`, `sandbox/`, `calibration/`, `runtime/pipeline.py`, `runtime/session_context.py`, `safety/safety_gate.py` and `gestures/gesture_stabilizer.py` (with `dwell_detector.py` and `gesture_history.py`) describe a more formal intent-first design: stable gestures become typed intents, a safety gate approves them, and a sandbox can simulate them. `SafetyGate` always allows a pause intent. It does not know about safe mode yet. They are covered by tests in `tests/test_foundation_modules.py` and `tests/test_gesture_stabilizer.py`, but the running application does not use them. They are experimental. `IntentResolver` takes a `ProfileManager` and looks gestures up in the active profile through `action_for_gesture` in `control/actions.py`, which the live dispatcher also uses, so both map a gesture to the same action. An action with no matching intent type resolves to nothing.

## Safety boundary

Desktop control is off by default. It turns on only with `python main.py --cursor --control` and the typed phrase `ENABLE AEGISHAND CONTROL`. `control.enabled_on_startup` cannot bypass the phrase while `runtime.require_control_permission` is true.
