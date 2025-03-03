from __future__ import annotations

from pathlib import Path

import pytest

from aegishand.safety.action_policy import ActionPolicy, ActionPolicyError


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "policies.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_project_policy_file_loads_and_uses_live_action_names() -> None:
    policy = ActionPolicy.from_yaml("config/action_policies.yaml")

    assert policy.risk_of("presentation_next") == "low"
    assert policy.risk_of("drag") == "medium"


def test_unlisted_action_is_low_risk() -> None:
    assert ActionPolicy.empty().risk_of("left_click") == "low"
    assert ActionPolicy.empty().is_high_risk("left_click") is False


def test_high_risk_is_reported(tmp_path: Path) -> None:
    policy = ActionPolicy.from_yaml(_write(tmp_path, "actions:\n  security_lock:\n    risk: high\n"))

    assert policy.is_high_risk("security_lock") is True


def test_unknown_action_name_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ActionPolicyError, match="next_slide"):
        ActionPolicy.from_yaml(_write(tmp_path, "actions:\n  next_slide:\n    risk: low\n"))


def test_unknown_risk_level_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ActionPolicyError, match="extreme"):
        ActionPolicy.from_yaml(_write(tmp_path, "actions:\n  left_click:\n    risk: extreme\n"))


def test_lists_high_risk_actions(tmp_path: Path) -> None:
    policy = ActionPolicy.from_yaml(
        _write(tmp_path, "actions:\n  security_lock:\n    risk: high\n  left_click:\n    risk: low\n")
    )

    assert policy.high_risk_actions() == ("security_lock",)


def test_project_policy_marks_only_the_workstation_lock_high_risk() -> None:
    policy = ActionPolicy.from_yaml("config/action_policies.yaml")

    assert policy.high_risk_actions() == ("security_lock",)
