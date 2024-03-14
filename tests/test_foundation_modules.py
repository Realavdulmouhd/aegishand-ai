"""
The core/intent/interaction/sandbox modules are not wired into the live
runtime yet. These tests pin their current behaviour.
"""

from __future__ import annotations

from aegishand.core.events import StableGesture
from aegishand.core.types import Handedness, RiskLevel
from aegishand.intent.intent_resolver import IntentResolver
from aegishand.intent.intent_types import IntentType
from aegishand.interaction.gesture_grammar import GestureGrammar
from aegishand.runtime.app_state import InteractionState
from aegishand.runtime.session_context import SessionContext
from aegishand.safety.action_policy import ActionPolicy
from aegishand.safety.safety_gate import SafetyGate
from aegishand.sandbox.sandbox_controller import SandboxController


def stable(name: str) -> StableGesture:
    return StableGesture(name=name, confidence=0.95, hold_time_ms=300, handedness=Handedness.RIGHT)


def test_intent_resolver_maps_mouse_gestures() -> None:
    intent = IntentResolver().resolve(stable("pinch"), current_mode="mouse")

    assert intent is not None
    assert intent.intent is IntentType.LEFT_CLICK


def test_intent_resolver_returns_none_for_unknown_gesture() -> None:
    assert IntentResolver().resolve(stable("fist"), current_mode="mouse") is None


def test_safety_gate_blocks_without_permission() -> None:
    intent = IntentResolver().resolve(stable("pinch"), current_mode="mouse")
    assert intent is not None

    decision = SafetyGate(SessionContext(), policy=ActionPolicy.empty()).evaluate(intent)

    assert decision.allowed is False
    assert decision.risk_level is RiskLevel.BLOCKED


def test_safety_gate_allows_with_permission_and_reports_policy_risk() -> None:
    intent = IntentResolver().resolve(stable("pinch"), current_mode="mouse")
    assert intent is not None
    context = SessionContext(control_enabled=True)

    decision = SafetyGate(context, policy=ActionPolicy.from_yaml("config/action_policies.yaml")).evaluate(intent)

    assert decision.allowed is True
    assert decision.risk_level is RiskLevel.LOW


def test_sandbox_only_describes_the_intent() -> None:
    intent = IntentResolver().resolve(stable("peace"), current_mode="mouse")
    assert intent is not None

    assert SandboxController().simulate(intent) == "[SANDBOX] Intent simulated: right_click"


def test_gesture_grammar_arms_then_controls() -> None:
    grammar = GestureGrammar()

    assert grammar.transition("open_palm") is InteractionState.ARMED
    assert grammar.transition("index_point") is InteractionState.CONTROLLING
