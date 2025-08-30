from __future__ import annotations

from aegishand.core.events import SafetyDecision
from aegishand.core.types import RiskLevel, SafetyState
from aegishand.intent.intent_types import IntentType, ResolvedIntent
from aegishand.runtime.session_context import SessionContext
from aegishand.safety.action_policy import ActionPolicy

PAUSE_INTENTS = frozenset({IntentType.PAUSE_CONTROL, IntentType.EMERGENCY_PAUSE, IntentType.SECURITY_PAUSE})


class SafetyGate:
    def __init__(
        self,
        context: SessionContext,
        policy: ActionPolicy | None = None,
    ) -> None:
        self.context = context
        self.policy = policy or ActionPolicy.from_yaml("config/action_policies.yaml")

    def evaluate(
        self,
        intent: ResolvedIntent,
    ) -> SafetyDecision:

        # Pausing only takes control away, so it is never refused.
        if intent.intent in PAUSE_INTENTS:
            return SafetyDecision(
                allowed=True,
                reason="Pause is always allowed",
                risk_level=RiskLevel(self.policy.risk_of(intent.intent.value)),
            )

        if (
            self.context.safety_state
            == SafetyState.EMERGENCY_STOPPED
        ):
            return SafetyDecision(
                allowed=False,
                reason="Emergency stop active",
                risk_level=RiskLevel.BLOCKED,
            )

        if not self.context.control_enabled:
            return SafetyDecision(
                allowed=False,
                reason="Control permission not enabled",
                risk_level=RiskLevel.BLOCKED,
            )

        return SafetyDecision(
            allowed=True,
            reason="Action approved",
            risk_level=RiskLevel(self.policy.risk_of(intent.intent.value)),
        )
