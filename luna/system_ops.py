"""Safe local system and app/web actions with authentication checks."""

import ctypes
from dataclasses import dataclass
import os
import subprocess
import webbrowser
from typing import Callable, Dict, Optional

from luna.auth import AuthManager


WEB_SHORTCUTS: Dict[str, str] = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "gmail": "https://mail.google.com",
    "wikipedia": "https://www.wikipedia.org",
    "github": "https://github.com",
    "whatsapp": "https://web.whatsapp.com",
}

APP_COMMANDS: Dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "vs code": ["code"],
    "vscode": ["code"],
}


@dataclass(frozen=True)
class SystemResult:
    handled: bool
    message: str


class SystemController:
    """Executes deterministic local commands with mockable OS hooks."""

    def __init__(
        self,
        auth: AuthManager,
        url_opener: Callable[[str], bool] = webbrowser.open,
        process_launcher: Callable[[list[str]], object] = subprocess.Popen,
        os_runner: Callable[[str], int] = os.system,
        lock_fn: Optional[Callable[[], object]] = None,
        key_presser: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.auth = auth
        self._open_url = url_opener
        self._launch = process_launcher
        self._os_run = os_runner
        self._lock_fn = lock_fn or self._default_lock
        self._press_key = key_presser or self._default_press_key

    @staticmethod
    def _default_lock() -> object:
        if hasattr(ctypes, "windll"):
            return ctypes.windll.user32.LockWorkStation()
        raise RuntimeError("Workstation lock is only supported on Windows.")

    @staticmethod
    def _default_press_key(key: str) -> None:
        import pyautogui

        pyautogui.press(key)

    def execute(self, query: str) -> SystemResult:
        text = query.strip().lower()

        # Protected actions require valid authentication first.
        protected_keywords = ("shutdown", "restart", "lock", "delete")
        if any(word in text for word in protected_keywords):
            if not self.auth.is_authenticated:
                return SystemResult(True, "Access denied. Please authenticate first.")
            if "shutdown" in text:
                self._os_run("shutdown /s /t 5")
                return SystemResult(True, "Shutting down the system in 5 seconds.")
            if "restart" in text:
                self._os_run("shutdown /r /t 5")
                return SystemResult(True, "Restarting the system in 5 seconds.")
            if "lock" in text:
                self._lock_fn()
                return SystemResult(True, "Locking the workstation.")
            if "delete" in text:
                return SystemResult(
                    True,
                    "File deletion via voice is disabled for safety; use explicit file tools.",
                )

        if "increase volume" in text or "volume up" in text:
            for _ in range(5):
                self._press_key("volumeup")
            return SystemResult(True, "Increased volume.")

        if "decrease volume" in text or "volume down" in text:
            for _ in range(5):
                self._press_key("volumedown")
            return SystemResult(True, "Decreased volume.")

        if "mute volume" in text:
            self._press_key("volumemute")
            return SystemResult(True, "Toggled volume mute.")

        if text.startswith("open "):
            target = text[5:].strip()
            if target in WEB_SHORTCUTS:
                self._open_url(WEB_SHORTCUTS[target])
                return SystemResult(True, f"Opening {target.title()}.")
            if target in APP_COMMANDS:
                try:
                    self._launch(APP_COMMANDS[target])
                    return SystemResult(True, f"Opening {target}.")
                except FileNotFoundError:
                    return SystemResult(True, f"Could not find application '{target}'.")

        return SystemResult(False, "")
