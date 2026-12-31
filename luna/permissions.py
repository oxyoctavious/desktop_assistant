"""Small, explicit permission policy for tools exposed to the assistant model."""

from dataclasses import dataclass
from enum import Enum
from typing import Mapping


class PermissionLevel(str, Enum):
    READ = "read"
    PREPARE = "prepare"
    EXECUTE = "execute"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class ToolPermission:
    level: PermissionLevel
    requires_confirmation: bool = False


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    level: PermissionLevel
    requires_confirmation: bool
    reason: str


DEFAULT_TOOL_PERMISSIONS: Mapping[str, ToolPermission] = {
    "list_tasks": ToolPermission(PermissionLevel.READ),
    "list_notes": ToolPermission(PermissionLevel.READ),
    "read_note": ToolPermission(PermissionLevel.READ),
    "read_safe_file": ToolPermission(PermissionLevel.READ),
    "read_office_document": ToolPermission(PermissionLevel.READ),
    "prepare_office_document": ToolPermission(PermissionLevel.PREPARE),
    "write_office_document": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
    "read_clipboard": ToolPermission(PermissionLevel.READ),
    "web_lookup": ToolPermission(PermissionLevel.READ),
    "add_task": ToolPermission(PermissionLevel.EXECUTE),
    "complete_task": ToolPermission(PermissionLevel.EXECUTE),
    "save_note": ToolPermission(PermissionLevel.EXECUTE),
    "open_application": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
    "lock_workstation": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
    "shutdown_system": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
    "restart_system": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
    "coding_mode": ToolPermission(
        PermissionLevel.EXECUTE, requires_confirmation=True
    ),
}


class PermissionPolicy:
    """Deny unknown/restricted tools and require confirmation when a tool declares it."""

    def __init__(self, permissions: Mapping[str, ToolPermission] = DEFAULT_TOOL_PERMISSIONS) -> None:
        self.permissions = dict(permissions)

    def evaluate(self, action: str, confirmed: bool = False) -> PermissionDecision:
        permission = self.permissions.get(action)
        if permission is None:
            return PermissionDecision(
                False,
                PermissionLevel.RESTRICTED,
                False,
                f"Tool '{action}' is not registered and is blocked.",
            )
        if permission.level == PermissionLevel.RESTRICTED:
            return PermissionDecision(
                False, permission.level, False, f"Tool '{action}' is restricted and blocked."
            )
        if permission.requires_confirmation and not confirmed:
            return PermissionDecision(
                False,
                permission.level,
                True,
                f"Tool '{action}' requires user confirmation before execution.",
            )
        return PermissionDecision(
            True,
            permission.level,
            permission.requires_confirmation,
            f"Allowed by {permission.level.value} policy.",
        )
