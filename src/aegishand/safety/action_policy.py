from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml

from aegishand.control.actions import KNOWN_ACTIONS

RISK_LEVELS = ("low", "medium", "high")


class ActionPolicyError(RuntimeError):
    """Raised when the action policy file is missing or invalid."""


class ActionPolicy:
    """
    Risk level per action, read from config/action_policies.yaml.

    Actions not listed are low risk. When safe mode is on, the dispatcher
    blocks every action marked ``high``.
    """

    def __init__(self, risks: Mapping[str, str]) -> None:
        for action_name, risk in risks.items():
            if action_name not in KNOWN_ACTIONS:
                raise ActionPolicyError(f"Action policy names an unknown action: '{action_name}'.")

            if risk not in RISK_LEVELS:
                raise ActionPolicyError(
                    f"Action '{action_name}' has unknown risk '{risk}'. Use one of: {', '.join(RISK_LEVELS)}."
                )

        self._risks = dict(risks)

    @classmethod
    def empty(cls) -> ActionPolicy:
        return cls({})

    @classmethod
    def from_yaml(cls, path: str | Path) -> ActionPolicy:
        policy_path = Path(path)

        if not policy_path.exists():
            raise ActionPolicyError(f"Action policy file was not found: {policy_path}")

        try:
            with policy_path.open("r", encoding="utf-8") as file:
                data: Any = yaml.safe_load(file) or {}
        except yaml.YAMLError as exc:
            raise ActionPolicyError(f"Invalid YAML inside {policy_path}") from exc

        actions = data.get("actions", {}) if isinstance(data, dict) else None

        if not isinstance(actions, dict):
            raise ActionPolicyError(f"{policy_path} must contain an 'actions' mapping.")

        risks: dict[str, str] = {}

        for action_name, entry in actions.items():
            if not isinstance(entry, dict):
                raise ActionPolicyError(f"Policy for '{action_name}' must be a mapping.")

            risks[str(action_name)] = str(entry.get("risk", "low")).strip().lower()

        return cls(risks)

    def risk_of(self, action_name: str) -> str:
        return self._risks.get(action_name, "low")

    def high_risk_actions(self) -> tuple[str, ...]:
        return tuple(sorted(name for name, risk in self._risks.items() if risk == "high"))

    def is_high_risk(self, action_name: str) -> bool:
        return self.risk_of(action_name) == "high"
