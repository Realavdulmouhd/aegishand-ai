"""Turn loaded settings into the config objects each module expects."""

from __future__ import annotations

from aegishand.camera.camera_stream import CameraStreamConfig
from aegishand.configuration.settings_loader import Settings
from aegishand.control.mouse_controller import CursorControllerConfig
from aegishand.control.system_controller import SystemControllerConfig
from aegishand.diagnostics.event_logger import DiagnosticEventLogger
from aegishand.drawing.air_canvas import AirCanvasConfig
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.safety_manager import SafetyManager
from aegishand.vision.hand_tracker import HandTrackerConfig

ACTION_POLICY_PATH = "config/action_policies.yaml"


def build_camera_config(settings: Settings) -> CameraStreamConfig:
    return CameraStreamConfig(
        index=settings.camera.index,
        width=settings.camera.width,
        height=settings.camera.height,
        fps_limit=settings.camera.fps_limit,
    )


def build_hand_tracker_config(settings: Settings) -> HandTrackerConfig:
    return HandTrackerConfig(
        max_hands=settings.tracking.max_hands,
        min_detection_confidence=settings.tracking.min_detection_confidence,
        min_tracking_confidence=settings.tracking.min_tracking_confidence,
    )


def build_cursor_config(settings: Settings) -> CursorControllerConfig:
    return CursorControllerConfig(
        screen_width=settings.control.screen_width,
        screen_height=settings.control.screen_height,
        smoothing_factor=settings.control.smoothing_factor,
        dead_zone_pixels=settings.control.dead_zone_pixels,
        edge_protection_pixels=settings.control.edge_protection_pixels,
        mirror_cursor=settings.control.mirror_cursor,
    )


def build_system_controller_config(settings: Settings) -> SystemControllerConfig:
    return SystemControllerConfig(
        volume_step=settings.system_control.volume_step,
        brightness_step=settings.system_control.brightness_step,
        allow_media_keys=settings.system_control.allow_media_keys,
        allow_brightness_control=settings.system_control.allow_brightness_control,
        allow_security_lock=settings.system_control.allow_security_lock,
    )


def build_air_canvas_config(settings: Settings) -> AirCanvasConfig:
    return AirCanvasConfig(
        brush_radius=settings.drawing.brush_radius,
        min_draw_distance=settings.drawing.min_draw_distance,
        overlay_opacity=settings.drawing.overlay_opacity,
    )


def build_safety_manager(settings: Settings) -> SafetyManager:
    # When permission is required, only the typed phrase may grant it.
    # enabled_on_startup applies only when the permission step is turned off.
    start_enabled = settings.control.enabled_on_startup and not settings.runtime.require_control_permission

    return SafetyManager(
        safe_mode=settings.runtime.safe_mode,
        require_permission=settings.runtime.require_control_permission,
        control_enabled=start_enabled,
    )


def build_profile_manager(settings: Settings, requested_profile: str | None) -> ProfileManager:
    return ProfileManager.from_yaml(
        path=settings.profiles.gestures_path,
        active_profile=requested_profile or settings.profiles.default_profile,
    )


def build_event_logger(settings: Settings) -> DiagnosticEventLogger:
    return DiagnosticEventLogger(
        enabled=settings.diagnostics.enabled,
        log_path=settings.diagnostics.log_path,
    )


def build_action_policy(path: str = ACTION_POLICY_PATH) -> ActionPolicy:
    return ActionPolicy.from_yaml(path)
