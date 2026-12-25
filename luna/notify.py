"""Windows toast notifications for reminder alerts (TTS/HUD still fire without this)."""

from __future__ import annotations


def show_windows_toast(title: str, message: str) -> bool:
    """Show a notification. Returns True if the OS accepted it."""
    body = (message or "").strip()
    heading = (title or "ORION").strip() or "ORION"
    if not body:
        return False
    try:
        from winotify import Notification

        toast = Notification(app_id="ORION", title=heading, msg=body[:180], duration="long")
        toast.show()
        return True
    except Exception:
        return False
