"""Allowlisted, auditable entry points for local Windows application control."""

import subprocess
from typing import Callable, Dict, List, Tuple


APPLICATION_COMMANDS: Dict[str, List[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "vs code": ["code"],
    "vscode": ["code"],
    "file explorer": ["explorer.exe"],
}


class ComputerAgent:
    """Launch only named applications from a fixed allowlist; never accepts commands."""

    def __init__(
        self,
        process_launcher: Callable[[List[str]], object] = subprocess.Popen,
        applications: Dict[str, List[str]] | None = None,
    ) -> None:
        self._launch = process_launcher
        self._applications = dict(applications or APPLICATION_COMMANDS)

    def supported_applications(self) -> Tuple[str, ...]:
        return tuple(sorted({"vs code" if name == "vscode" else name for name in self._applications}))

    def launch_application(self, name: str) -> str:
        normalized = " ".join(name.strip().lower().split())
        command = self._applications.get(normalized)
        if command is None:
            return (
                f"Application '{name}' is not in LUNA's launch allowlist. "
                f"Supported: {', '.join(self.supported_applications())}."
            )
        try:
            self._launch(list(command))
        except FileNotFoundError:
            return f"Could not find application '{normalized}'."
        except OSError as exc:
            return f"Could not launch application '{normalized}': {exc}"
        return f"Launch request sent for {normalized}."
