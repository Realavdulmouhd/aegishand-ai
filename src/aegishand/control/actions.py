"""Names of every action the dispatcher can run, grouped by what runs them."""

from __future__ import annotations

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
