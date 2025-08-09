from aegishand.safety.safety_manager import SafetyManager


def test_permission_required_blocks_action_before_control_enabled() -> None:
    safety = SafetyManager(
        safe_mode=True,
        require_permission=True,
        control_enabled=False,
    )

    assert safety.can_execute_action("move_cursor") is False
    assert "permission" in safety.last_block_reason.lower()


def test_permission_allows_action_after_request() -> None:
    safety = SafetyManager(
        safe_mode=True,
        require_permission=True,
        control_enabled=False,
    )

    safety.request_control_permission()

    assert safety.can_execute_action("move_cursor") is True


def test_emergency_stop_blocks_action() -> None:
    safety = SafetyManager(
        safe_mode=True,
        require_permission=True,
        control_enabled=True,
    )

    safety.trigger_emergency_stop()

    assert safety.can_execute_action("left_click") is False
    assert safety.control_enabled is False
    assert safety.emergency_stopped is True


def test_safe_mode_blocks_dangerous_action() -> None:
    safety = SafetyManager(
        safe_mode=True,
        require_permission=True,
        control_enabled=True,
    )

    assert safety.can_execute_action("dangerous_test", is_dangerous=True) is False
    assert "dangerous" in safety.last_block_reason.lower()


def test_resume_is_blocked_when_permission_was_never_granted() -> None:
    manager = SafetyManager(safe_mode=True, require_permission=True)

    manager.resume_control()

    assert manager.control_enabled is False
    assert manager.can_execute_action("left_click") is False


def test_resume_after_granted_permission_and_pause() -> None:
    manager = SafetyManager(safe_mode=True, require_permission=True)
    manager.request_control_permission()
    manager.pause_control()

    manager.resume_control()

    assert manager.control_enabled is True


def test_enabled_on_startup_counts_as_granted_only_without_permission_requirement() -> None:
    manager = SafetyManager(safe_mode=True, require_permission=False, control_enabled=True)
    manager.pause_control()

    manager.resume_control()

    assert manager.control_enabled is True


def test_pause_blocks_actions_when_permission_is_not_required() -> None:
    manager = SafetyManager(safe_mode=True, require_permission=False, control_enabled=True)

    manager.pause_control()

    assert manager.can_execute_action("left_click") is False
    assert "paused" in manager.last_block_reason.lower()


def test_resume_without_permission_ends_the_pause_but_leaves_control_off() -> None:
    safety = SafetyManager(safe_mode=True, require_permission=True)

    safety.pause_control()
    assert safety.local_actions_allowed is False

    safety.resume_control()
    assert safety.local_actions_allowed is True
    assert safety.control_enabled is False


def test_emergency_stop_blocks_local_actions_even_after_resume() -> None:
    safety = SafetyManager(safe_mode=True, require_permission=True)
    safety.request_control_permission()

    safety.trigger_emergency_stop()
    safety.resume_control()

    assert safety.local_actions_allowed is False


def test_granting_permission_ends_a_pause() -> None:
    safety = SafetyManager(safe_mode=True, require_permission=True)
    safety.pause_control()

    safety.request_control_permission()

    assert not safety.paused
    assert safety.control_enabled
