"""
The core/intent/interaction/sandbox modules are not wired into the live
runtime yet. These tests pin their current behaviour.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from aegishand.core.events import StableGesture
from aegishand.core.types import Handedness, RiskLevel
from aegishand.intent.intent_resolver import IntentResolver
from aegishand.intent.intent_types import IntentType, ResolvedIntent
from aegishand.interaction.gesture_grammar import GestureGrammar
from aegishand.profiles.profile_manager import ProfileManager
from aegishand.runtime.app_state import InteractionState
from aegishand.runtime.session_context import SessionContext
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.safety_gate import SafetyGate
from aegishand.sandbox.sandbox_controller import SandboxController


def stable(name: str) -> StableGesture:
    return StableGesture(name=name, confidence=0.95, hold_time_ms=300, handedness=Handedness.RIGHT)


def resolver(profile: str = "default") -> IntentResolver:
    return IntentResolver(ProfileManager.from_yaml(path="config/gestures.yaml", active_profile=profile))


def test_intent_resolver_follows_the_active_profile() -> None:
    pinch = resolver().resolve(stable("pinch"), current_mode="mouse")
    peace = resolver().resolve(stable("peace"), current_mode="mouse")

    assert pinch is not None and pinch.intent is IntentType.DRAG
    assert peace is not None and peace.intent is IntentType.LEFT_CLICK


def test_intent_resolver_returns_none_where_the_profile_maps_nothing() -> None:
    assert resolver().resolve(stable("peace"), current_mode="scroll") is None
    assert resolver("accessibility").resolve(stable("peace"), current_mode="mouse") is None


def test_intent_resolver_keeps_the_stop_gesture_in_unmapped_modes() -> None:
    intent = resolver("accessibility").resolve(stable("fist"), current_mode="media")

    assert intent is not None and intent.intent is IntentType.PAUSE_CONTROL


def test_intent_resolver_uses_live_slide_action_names() -> None:
    intent = resolver().resolve(stable("index_point"), current_mode="presentation")

    assert intent is not None and intent.intent is IntentType.NEXT_SLIDE
    assert intent.intent.value == "presentation_next"


def test_safety_gate_blocks_without_permission() -> None:
    intent = resolver().resolve(stable("pinch"), current_mode="mouse")
    assert intent is not None

    decision = SafetyGate(SessionContext(), policy=ActionPolicy.empty()).evaluate(intent)

    assert decision.allowed is False
    assert decision.risk_level is RiskLevel.BLOCKED


def test_safety_gate_allows_with_permission_and_reports_policy_risk() -> None:
    intent = resolver().resolve(stable("pinch"), current_mode="mouse")
    assert intent is not None
    context = SessionContext(control_enabled=True)

    decision = SafetyGate(context, policy=ActionPolicy.from_yaml("config/action_policies.yaml")).evaluate(intent)

    assert decision.allowed is True
    assert decision.risk_level is RiskLevel.MEDIUM


def test_sandbox_only_describes_the_intent() -> None:
    intent = resolver().resolve(stable("peace"), current_mode="mouse")
    assert intent is not None

    assert SandboxController().simulate(intent) == "[SANDBOX] Intent simulated: left_click"


def test_gesture_grammar_arms_then_controls() -> None:
    grammar = GestureGrammar()

    assert grammar.transition("open_palm") is InteractionState.ARMED
    assert grammar.transition("index_point") is InteractionState.CONTROLLING


def test_two_hand_lock_resolves_to_the_emergency_pause() -> None:
    intent = resolver().resolve(stable("two_hand_lock"), current_mode="mouse")

    assert intent is not None
    assert intent.intent is IntentType.EMERGENCY_PAUSE


def test_resolver_uses_the_same_aliases_and_stop_defaults_as_the_dispatcher(tmp_path: Path) -> None:
    profiles = tmp_path / "gestures.yaml"
    profiles.write_text("profiles:\n  default:\n    mouse:\n      peace: click\n      fist: none\n", encoding="utf-8")
    resolver_for_file = IntentResolver(ProfileManager.from_yaml(path=profiles))

    click = resolver_for_file.resolve(stable("peace"), current_mode="mouse")
    stop = resolver_for_file.resolve(stable("fist"), current_mode="mouse")

    assert click is not None and click.intent is IntentType.LEFT_CLICK
    assert stop is not None and stop.intent is IntentType.PAUSE_CONTROL


@pytest.mark.parametrize(
    "intent_type", [IntentType.PAUSE_CONTROL, IntentType.EMERGENCY_PAUSE, IntentType.SECURITY_PAUSE]
)
def test_safety_gate_always_allows_a_pause(intent_type: IntentType) -> None:
    intent = ResolvedIntent(intent=intent_type, confidence=0.95, source_gesture="fist", mode="mouse")

    decision = SafetyGate(SessionContext(), policy=ActionPolicy.empty()).evaluate(intent)

    assert decision.allowed
