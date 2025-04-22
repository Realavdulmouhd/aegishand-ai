"""Names of every action the dispatcher can run, grouped by what runs them."""

from __future__ import annotations

from aegishand.profiles.profile_manager import STOP_GESTURE_DEFAULTS, ProfileManager

MOUSE_ACTIONS = frozenset(
    {
        "move_cursor",
        "left_click",
        "right_click",
        "drag",
        "update_drag",
        "end_drag",
        "scroll",
        "scroll_up",
        "scroll_down",
    }
)

SYSTEM_ACTIONS = frozenset(
    {
        "play_pause",
        "next_track",
        "previous_track",
        "mute",
        "volume_up",
        "volume_down",
        "brightness_up",
        "brightness_down",
        "presentation_start",
        "presentation_next",
        "presentation_previous",
        "presentation_blank",
        "presentation_unblank",
        "presentation_zoom_in",
        "presentation_zoom_out",
        "security_lock",
    }
)

# Actions that only change AegisHand's own state.
PAUSE_ACTIONS = frozenset({"pause_control", "emergency_pause"})
SECURITY_STATE_ACTIONS = frozenset({"security_pause", "security_resume"})
SAFETY_ACTIONS = PAUSE_ACTIONS | SECURITY_STATE_ACTIONS

# Actions that only affect the preview window.
LOCAL_ACTIONS = frozenset({"draw_air", "clear_canvas"})

KNOWN_ACTIONS = MOUSE_ACTIONS | SYSTEM_ACTIONS | SAFETY_ACTIONS | LOCAL_ACTIONS

# Fired once per gesture hold. Holding the gesture does not repeat them.
ONCE_PER_HOLD_ACTIONS = frozenset(
    {
        "left_click",
        "right_click",
        "play_pause",
        "next_track",
        "previous_track",
        "mute",
        "presentation_start",
        "presentation_next",
        "presentation_previous",
        "presentation_blank",
        "presentation_unblank",
        "presentation_zoom_in",
        "presentation_zoom_out",
        "security_lock",
        "security_pause",
        "security_resume",
        "clear_canvas",
    }
)

NO_ACTION = frozenset({"none", "no_action", ""})

# Other names a profile may use for an action.
ACTION_ALIASES = {
    "click": "left_click",
    "primary_click": "left_click",
    "secondary_click": "right_click",
    "pinch": "drag",
    "drag_start": "drag",
    "pinch_start": "drag",
    "start_drag": "drag",
    "pinch_release": "end_drag",
    "release_drag": "end_drag",
    "release_pinch": "end_drag",
    "stop": "pause_control",
    "pause": "pause_control",
    "next_slide": "presentation_next",
    "previous_slide": "presentation_previous",
    "blank_screen": "presentation_blank",
    "start_presentation": "presentation_start",
    "lock": "security_lock",
    "lock_screen": "security_lock",
    "workstation_lock": "security_lock",
    "security_stop": "security_pause",
    "safe_pause": "security_pause",
    "safe_resume": "security_resume",
}


def normalize_action(action_name: str | None) -> str:
    if action_name is None:
        return "no_action"

    normalized = str(action_name).strip().lower()
    return ACTION_ALIASES.get(normalized, normalized)


def action_for_gesture(profile_manager: ProfileManager, mode: str, gesture_label: str) -> str:
    """The action the active profile gives this gesture in this mode, or "no_action"."""
    action = profile_manager.resolve_action(mode=mode, gesture=gesture_label)

    # Also covers a profile that maps a stop gesture to nothing: YAML null,
    # "none", "no_action" or "".
    if action is None or normalize_action(action) in NO_ACTION:
        action = STOP_GESTURE_DEFAULTS.get(gesture_label, "no_action")

    return normalize_action(action)
