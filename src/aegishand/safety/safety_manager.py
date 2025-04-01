from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class SafetyManager:
    safe_mode: bool
    require_permission: bool
    control_enabled: bool = False
    emergency_stopped: bool = False
    last_block_reason: str = "none"
    permission_granted: bool = field(default=False, init=False)
    # Separate from control_enabled: in preview, control is never on, but a
    # pause still has to stop air drawing.
    paused: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        # Starting with control enabled means the caller already holds permission.
        self.permission_granted = self.control_enabled

    def request_control_permission(self) -> None:
        if self.emergency_stopped:
            self.last_block_reason = "Emergency stop is active."
            return

        self.permission_granted = True
        self.control_enabled = True
        self.paused = False
        self.last_block_reason = "none"

    def pause_control(self) -> None:
        self.paused = True
        self.control_enabled = False
        self.last_block_reason = "Control is paused."

    def resume_control(self) -> None:
        if self.emergency_stopped:
            self.last_block_reason = "Emergency stop is active. Restart the runtime to control again."
            return

        self.paused = False

        if self.require_permission and not self.permission_granted:
            self.last_block_reason = "Control permission was never granted."
            return

        self.control_enabled = True
        self.last_block_reason = "none"

    def trigger_emergency_stop(self) -> None:
        self.emergency_stopped = True
        self.control_enabled = False
        self.last_block_reason = "Emergency stop was triggered."

    @property
    def local_actions_allowed(self) -> bool:
        """Air drawing needs no permission, but stops while paused or after an emergency stop."""
        return not self.paused and not self.emergency_stopped

    def can_execute_action(self, action_name: str, is_dangerous: bool = False) -> bool:
        if self.emergency_stopped:
            self.last_block_reason = f"Blocked '{action_name}' because emergency stop is active."
            return False

        if not self.control_enabled:
            if self.permission_granted:
                self.last_block_reason = f"Blocked '{action_name}' because control is paused."
            elif not self.require_permission:
                self.last_block_reason = f"Blocked '{action_name}' because control is off."
            else:
                self.last_block_reason = f"Blocked '{action_name}' because control permission is not active."
            return False

        if self.safe_mode and is_dangerous:
            self.last_block_reason = f"Blocked dangerous action '{action_name}' while safe mode is active."
            return False

        self.last_block_reason = "none"
        return True
