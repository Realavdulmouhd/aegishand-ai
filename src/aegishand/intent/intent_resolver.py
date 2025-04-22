from __future__ import annotations

from aegishand.control.actions import action_for_gesture
from aegishand.core.events import StableGesture
from aegishand.intent.intent_types import (
    IntentType,
    ResolvedIntent,
)
from aegishand.profiles.profile_manager import ProfileManager

INTENTS_BY_ACTION = {intent.value: intent for intent in IntentType}


class IntentResolver:
    """
    Converts stable gestures into semantic intents.

    Mappings come from the active profile, through the same lookup the live
    dispatcher uses, so both read a gesture the same way.
    """

    def __init__(self, profile_manager: ProfileManager) -> None:
        self.profile_manager = profile_manager

    def resolve(
        self,
        gesture: StableGesture,
        current_mode: str,
    ) -> ResolvedIntent | None:
        action = action_for_gesture(self.profile_manager, current_mode, gesture.name)
        intent = INTENTS_BY_ACTION.get(action)

        if intent is None:
            return None

        return ResolvedIntent(
            intent=intent,
            confidence=gesture.confidence,
            source_gesture=gesture.name,
            mode=current_mode,
        )
