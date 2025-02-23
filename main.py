from __future__ import annotations

import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

PROJECT_ROOT = Path(__file__).resolve().parent
SRC_ROOT = PROJECT_ROOT / "src"

if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from aegishand.camera.camera_stream import CameraStreamError, run_camera_preview
from aegishand.configuration.builders import (
    build_action_policy,
    build_air_canvas_config,
    build_camera_config,
    build_cursor_config,
    build_event_logger,
    build_hand_tracker_config,
    build_profile_manager,
    build_safety_manager,
    build_system_controller_config,
)
from aegishand.configuration.settings_loader import Settings, SettingsError, load_settings
from aegishand.control.mouse_controller import MouseController, MouseControllerError
from aegishand.control.system_controller import SystemController, SystemControllerError
from aegishand.diagnostics.app_logger import build_logger
from aegishand.drawing.air_canvas import AirCanvas
from aegishand.gestures.rule_based_recognizer import RuleBasedGestureRecognizer
from aegishand.gestures.two_hand_recognizer import TwoHandGestureRecognizer
from aegishand.modes.mode_manager import ModeManager
from aegishand.profiles.profile_manager import ProfileError, ProfileManager
from aegishand.runtime.gesture_runtime import run_gesture_runtime
from aegishand.runtime.recording import RecordingError, SessionRecorder, load_recording
from aegishand.runtime.replay import ReplayReport, replay_recording
from aegishand.safety.action_policy import ActionPolicy, ActionPolicyError
from aegishand.safety.cooldown import CooldownManager
from aegishand.startup import PERMISSION_PHRASE, ask_for_permission, parse_args
from aegishand.ui.display import DisplayError
from aegishand.ui.hud import ProfessionalHUD
from aegishand.vision.hand_tracker import HandTrackerError


def describe_safe_mode(enabled: bool, action_policy: ActionPolicy) -> str:
    if not enabled:
        return "Off"

    high_risk = action_policy.high_risk_actions()

    if not high_risk:
        return "On (no actions are marked high risk, so nothing extra is blocked)"

    return f"On (blocks {', '.join(high_risk)})"


def show_startup_summary(settings: Settings, profile_manager: ProfileManager, action_policy: ActionPolicy) -> None:
    console = Console()
    safety_manager = build_safety_manager(settings)

    console.print(
        Panel.fit(
            "[bold]AegisHand AI[/bold]\n"
            "Configuration loaded. Desktop control stays off until you allow it.",
            border_style="green",
        )
    )

    status_table = Table(title="Startup Status")
    status_table.add_column("Component", style="bold")
    status_table.add_column("Status")

    status_table.add_row("Configuration", "Loaded")
    status_table.add_row("Active Profile", profile_manager.active_profile_name)
    status_table.add_row("Available Profiles", ", ".join(profile_manager.list_profiles()))
    status_table.add_row("Default Mode", profile_manager.active_profile.default_mode)
    status_table.add_row("Gesture Confirmation", f"{settings.safety.gesture_confirm_frames} frames")
    status_table.add_row("Safe Mode", describe_safe_mode(safety_manager.safe_mode, action_policy))
    status_table.add_row("Control Permission", "Required" if safety_manager.require_permission else "Not required")
    status_table.add_row("PyAutoGUI Fail-safe", "On" if settings.safety.pyautogui_failsafe else "OFF")
    status_table.add_row(
        "Diagnostics Log",
        settings.diagnostics.log_path if settings.diagnostics.enabled else "Off",
    )
    status_table.add_row("Desktop Control", "Off")

    console.print(status_table)

    console.print(
        "\n[bold yellow]Safety note:[/bold yellow] Real desktop control requires "
        "`--cursor --control` and a typed permission phrase."
    )


def confirm_desktop_control(console: Console) -> bool:
    console.print("\n[bold red]Desktop control is about to be enabled.[/bold red]")
    console.print("AegisHand AI may move, click, drag, scroll, control slides, media, volume, or brightness.")
    console.print("Air drawing stays inside the preview window.")
    console.print(
        "Keys in the preview window: [bold]E[/bold] emergency stop, [bold]P[/bold] pause, "
        "[bold]Q[/bold] or [bold]Esc[/bold] close."
    )
    console.print("PyAutoGUI fail-safe: moving the mouse into a screen corner stops control.")
    console.print(f"To continue, type exactly: [bold]{PERMISSION_PHRASE}[/bold]\n")
    console.print("Permission phrase: ", end="")

    return ask_for_permission()


def run_replay(
    path: str,
    requested_profile: str | None,
    settings: Settings,
    console: Console,
    confirm_frames: list[int] | None = None,
) -> int:
    frame_settings = confirm_frames or [settings.safety.gesture_confirm_frames]

    try:
        recording = load_recording(path)
        profile_manager = build_profile_manager(settings, requested_profile=requested_profile or recording.profile)
        action_policy = build_action_policy()
        reports = [
            replay_recording(
                recording,
                profile_manager=profile_manager,
                action_policy=action_policy,
                safe_mode=settings.runtime.safe_mode,
                gesture_confirm_frames=frames,
            )
            for frames in frame_settings
        ]
    except (RecordingError, ProfileError, ActionPolicyError) as exc:
        console.print(f"[bold red]Replay error:[/bold red] {exc}")
        return 1

    report = reports[0]
    console.print(
        f"Replayed {path}: {report.steps} passes over {report.duration:.1f}s, "
        f"{report.missing_frames} without a camera frame. "
        f"Profile [bold]{profile_manager.active_profile_name}[/bold], starting in {recording.mode} mode."
    )

    if report.emergency_stop_time is not None:
        console.print(f"Emergency stop pressed at {report.emergency_stop_time:.2f}s.")

    if confirm_frames:
        print_confirmation_comparison(console, frame_settings, reports)
    else:
        console.print(f"Gesture confirmation: {frame_settings[0]} frames.")
        print_replay_report(console, report)

    return 0


def describe_rate(report: ReplayReport) -> str:
    rate = report.triggers_per_minute()
    return "unknown" if rate is None else f"{rate:.1f}"


TRIGGER_NOTE = (
    "Cursor moves and button releases are not counted. A run of scroll, volume or brightness steps "
    "counts once, until it pauses for more than a second."
)


def print_confirmation_comparison(console: Console, frame_settings: list[int], reports: list[ReplayReport]) -> None:
    table = Table(title="Triggers for each confirmation setting")
    table.add_column("Confirm frames", justify="right")
    table.add_column("Triggers", justify="right")
    table.add_column("Per minute", justify="right")
    table.add_column("By action")

    for frames, report in zip(frame_settings, reports, strict=True):
        by_action = ", ".join(f"{action} {count}" for action, count in sorted(report.trigger_counts().items()))
        table.add_row(str(frames), str(report.triggers()), describe_rate(report), by_action)

    console.print(table)
    console.print(TRIGGER_NOTE)


def print_replay_report(console: Console, report: ReplayReport) -> None:
    console.print(f"Triggers: {report.triggers()} ({describe_rate(report)} per minute). {TRIGGER_NOTE}")

    counts = report.counts()

    if not counts:
        console.print("No action would have reached the desktop.")
        return

    table = Table(title="Actions that would have reached the desktop (control granted)")
    table.add_column("Action", style="bold")
    table.add_column("Times", justify="right")

    for action, count in sorted(counts.items()):
        table.add_row(action, str(count))

    console.print(table)

    timeline = [call for call in report.calls if call.action != "move_cursor"]

    if timeline:
        console.print("Timeline (cursor moves left out):")

        for call in timeline:
            console.print(f"  {call.time:7.2f}s  {call.action}")


def main() -> int:
    args = parse_args()
    console = Console()

    try:
        settings = load_settings()
    except SettingsError as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        return 1

    if args.replay:
        return run_replay(args.replay, args.profile, settings, console, confirm_frames=args.confirm_frames)

    try:
        profile_manager = build_profile_manager(settings, requested_profile=args.profile)
        action_policy = build_action_policy()
    except (ProfileError, ActionPolicyError) as exc:
        console.print(f"[bold red]Configuration error:[/bold red] {exc}")
        return 1

    logger = build_logger(
        name=settings.app.name,
        level=settings.logging.level,
        file_path=settings.logging.file_path if settings.logging.file_enabled else None,
    )

    event_logger = build_event_logger(settings)

    event_logger.log(
        "app_started",
        "Application started.",
        profile=profile_manager.active_profile_name,
        control_flag=args.control,
    )

    logger.info("Application started")
    logger.info("Active profile: %s", profile_manager.active_profile_name)

    show_startup_summary(settings, profile_manager, action_policy)

    mode_manager = ModeManager()
    mode_manager.set_mode(profile_manager.active_profile.default_mode)

    cooldown_manager = CooldownManager(default_seconds=settings.safety.action_cooldown_seconds)
    safety_manager = build_safety_manager(settings)
    air_canvas_config = build_air_canvas_config(settings)

    # Checked before the permission prompt so nobody types the phrase for nothing.
    # Opening the file still refuses an existing one, in case it appears meanwhile.
    if args.record and Path(args.record).exists():
        console.print(f"[bold red]Recording error:[/bold red] {args.record} already exists. Choose a new file name.")
        return 1

    desktop_control_enabled = False

    if args.control:
        if not confirm_desktop_control(console):
            console.print("[bold yellow]Permission was not granted. Desktop control stays OFF.[/bold yellow]")
            logger.warning("Desktop control permission was rejected")
            event_logger.log("permission_rejected", "Desktop control permission was rejected.")
            return 1

        safety_manager.request_control_permission()
        desktop_control_enabled = True
        logger.info("Desktop control permission granted")
        event_logger.log("permission_granted", "Desktop control permission was granted.")

    recorder: SessionRecorder | None = None

    try:
        if args.record:
            recorder = SessionRecorder(
                args.record,
                profile=profile_manager.active_profile_name,
                mode=mode_manager.get_mode().value,
            )
            console.print(f"Recording hand landmarks and keys to [bold]{args.record}[/bold]. No images are saved.")

        if args.cursor:
            mouse_controller = MouseController(
                config=build_cursor_config(settings),
                desktop_control_enabled=desktop_control_enabled,
                pyautogui_failsafe=settings.safety.pyautogui_failsafe,
            )

            system_controller = SystemController(
                config=build_system_controller_config(settings),
                desktop_control_enabled=desktop_control_enabled,
                pyautogui_failsafe=settings.safety.pyautogui_failsafe,
            )

            console.print("\n[bold cyan]Starting AegisHand gesture runtime...[/bold cyan]")
            console.print(f"Active profile: [bold]{profile_manager.active_profile_name}[/bold]")
            console.print(
                "Keys: E emergency stop, P pause/resume, M next mode, 1-7 pick mode, C clear canvas, Q close.\n"
            )

            run_gesture_runtime(
                camera_config=build_camera_config(settings),
                tracker_config=build_hand_tracker_config(settings),
                mode_manager=mode_manager,
                profile_manager=profile_manager,
                safety_manager=safety_manager,
                cooldown_manager=cooldown_manager,
                recognizer=RuleBasedGestureRecognizer(),
                two_hand_recognizer=TwoHandGestureRecognizer(),
                hud=ProfessionalHUD(),
                mouse_controller=mouse_controller,
                system_controller=system_controller,
                air_canvas=AirCanvas(config=air_canvas_config) if settings.drawing.enabled else None,
                event_logger=event_logger,
                logger=logger,
                gesture_confirm_frames=settings.safety.gesture_confirm_frames,
                camera_timeout_seconds=settings.safety.camera_timeout_seconds,
                action_policy=action_policy,
                recorder=recorder,
            )

        elif args.hands:
            console.print("\n[bold cyan]Starting AegisHand hand tracking HUD...[/bold cyan]")
            console.print("Show your hand to the camera. Press [bold]Q[/bold] or [bold]ESC[/bold] to close.\n")

            run_gesture_runtime(
                camera_config=build_camera_config(settings),
                tracker_config=build_hand_tracker_config(settings),
                mode_manager=mode_manager,
                profile_manager=profile_manager,
                safety_manager=safety_manager,
                cooldown_manager=cooldown_manager,
                recognizer=RuleBasedGestureRecognizer(),
                two_hand_recognizer=TwoHandGestureRecognizer(),
                hud=ProfessionalHUD(),
                mouse_controller=None,
                system_controller=None,
                air_canvas=AirCanvas(config=air_canvas_config) if settings.drawing.enabled else None,
                event_logger=event_logger,
                logger=logger,
                gesture_confirm_frames=settings.safety.gesture_confirm_frames,
                camera_timeout_seconds=settings.safety.camera_timeout_seconds,
                action_policy=action_policy,
                recorder=recorder,
            )

        elif args.camera:
            console.print("\n[bold cyan]Starting raw camera preview...[/bold cyan]")
            console.print("Press [bold]Q[/bold] or [bold]ESC[/bold] inside the camera window to close it.\n")

            run_camera_preview(
                config=build_camera_config(settings),
                logger=logger,
                camera_timeout_seconds=settings.safety.camera_timeout_seconds,
            )

    except (
        CameraStreamError,
        DisplayError,
        HandTrackerError,
        MouseControllerError,
        SystemControllerError,
        RecordingError,
    ) as exc:
        logger.error("Runtime error: %s", exc)
        event_logger.log("runtime_error", "Runtime error occurred.", error=str(exc))
        console.print(f"[bold red]Runtime error:[/bold red] {exc}")
        return 1
    finally:
        if recorder is not None:
            recorder.close()

    logger.info("Application closed")
    event_logger.log("app_closed", "Application closed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
