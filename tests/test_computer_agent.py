from luna.auth import AuthManager
from luna.computer_agent import ComputerAgent
from luna.system_ops import SystemController
from luna.tools import ToolRegistry


def test_computer_agent_launches_only_allowlisted_apps():
    launched = []
    agent = ComputerAgent(process_launcher=lambda command: launched.append(command))

    assert "Launch request sent for notepad" in agent.launch_application("Notepad")
    blocked = agent.launch_application("C:/Users/test/unknown.exe")

    assert launched == [["notepad.exe"]]
    assert "not in LUNA's launch allowlist" in blocked
    assert "unknown.exe" not in str(launched)


def test_system_controller_routes_app_launch_and_lists_supported_apps():
    launched = []
    system = SystemController(
        auth=AuthManager(pin=None),
        process_launcher=lambda command: launched.append(command),
    )

    opened = system.execute("open File Explorer")
    inventory = system.execute("list supported applications")

    assert opened.handled and "Launch request sent" in opened.message
    assert launched == [["explorer.exe"]]
    assert "notepad" in inventory.message and "file explorer" in inventory.message


def test_computer_tool_is_structured_and_permissioned(tmp_path):
    launched = []
    auth = AuthManager(pin=None)
    system = SystemController(
        auth=auth,
        process_launcher=lambda command: launched.append(command),
    )
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=tmp_path / "notes",
        auth=auth,
        system=system,
    )

    schemas = tools.select_schemas("please open calculator")
    result = tools.execute_tool_call("open_application", {"application": "calculator"})

    assert any(item["function"]["name"] == "open_application" for item in schemas)
    assert result.needs_confirmation
    assert launched == []
    confirmed = tools.confirm_pending(result.confirmation["id"])
    assert "Launch request sent for calculator" in confirmed.text
    assert launched == [["calc.exe"]]
