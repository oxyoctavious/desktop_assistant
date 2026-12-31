import sqlite3

from luna.permissions import PermissionLevel, PermissionPolicy, ToolPermission
from luna.auth import AuthManager
from luna.system_ops import SystemController
from luna.tools import ToolRegistry


def test_permission_policy_allows_registered_read_and_execute_tools():
    policy = PermissionPolicy()

    assert policy.evaluate("list_tasks").allowed
    write_decision = policy.evaluate("save_note")
    assert write_decision.allowed
    assert write_decision.level == PermissionLevel.EXECUTE
    app = policy.evaluate("open_application")
    assert not app.allowed
    assert app.requires_confirmation
    assert policy.evaluate("open_application", confirmed=True).allowed
    prepare = policy.evaluate("prepare_office_document")
    assert prepare.allowed
    assert prepare.level == PermissionLevel.PREPARE
    office_write = policy.evaluate("write_office_document")
    assert not office_write.allowed
    assert office_write.requires_confirmation
    assert office_write.level == PermissionLevel.EXECUTE
    assert policy.evaluate("write_office_document", confirmed=True).allowed


def test_permission_policy_blocks_unknown_and_restricted_tools():
    policy = PermissionPolicy(
        {
            "delete_file": ToolPermission(PermissionLevel.RESTRICTED),
        }
    )

    assert not policy.evaluate("unknown_tool").allowed
    assert not policy.evaluate("delete_file").allowed


def test_permission_policy_requires_confirmation_when_declared():
    policy = PermissionPolicy(
        {
            "send_email": ToolPermission(
                PermissionLevel.EXECUTE, requires_confirmation=True
            ),
        }
    )

    pending = policy.evaluate("send_email")
    assert not pending.allowed
    assert pending.requires_confirmation
    assert policy.evaluate("send_email", confirmed=True).allowed


def test_tool_dispatch_blocks_unknown_calls_and_audits_without_arguments(tmp_path):
    db_path = tmp_path / "luna.db"
    auth = AuthManager(pin="1234")
    tools = ToolRegistry(
        db_path=db_path,
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=SystemController(auth),
    )

    added = tools.execute_tool_call("add_task", {"title": "Private task text"})
    denied = tools.execute_tool_call("run_shell", {"command": "dangerous"})
    assert "Added task" in added.text
    assert "Permission denied" in denied.text

    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT action, permission, outcome FROM tool_audit ORDER BY id"
        ).fetchall()
    assert rows == [
        ("add_task", "execute", "completed"),
        ("run_shell", "restricted", "denied"),
    ]
