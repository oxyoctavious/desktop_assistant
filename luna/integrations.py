"""Integration settings framework. Candidate connectors stay off until a service is approved."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import json
from typing import Any, Mapping, Optional

from luna.api_keys import MemorySecretBackend, SecretBackend, WinCredSecretBackend, mask_secret
from luna.provenance import sanitize_label


INTEGRATION_CATALOG = (
    {
        "id": "calendar",
        "label": "Calendar",
        "category": "schedule",
        "permission": "Would read event titles and times only after a specific calendar service is approved.",
        "privacy": "No calendar data is sent while this connector is off.",
        "disclosure": "If a live service is approved later, event titles and times would leave this device.",
        "env_key": "ORION_CALENDAR_TOKEN",
    },
    {
        "id": "mail",
        "label": "Mail",
        "category": "communication",
        "permission": "Would read message metadata only after a specific mail service is approved.",
        "privacy": "No mail is sent or fetched while this connector is off.",
        "disclosure": "If a live service is approved later, subject lines and senders would leave this device.",
        "env_key": "ORION_MAIL_TOKEN",
    },
    {
        "id": "cloud_drive",
        "label": "Cloud drive",
        "category": "files",
        "permission": "Would list files in an approved folder only after a specific drive service is approved.",
        "privacy": "Local safe-folder files stay available when this connector is off.",
        "disclosure": "If a live service is approved later, file names from that drive would leave this device.",
        "env_key": "ORION_DRIVE_TOKEN",
    },
    {
        "id": "tasks",
        "label": "External tasks",
        "category": "work",
        "permission": "Would sync an external task list only after a specific service is approved.",
        "privacy": "Local SQLite tasks stay available when this connector is off.",
        "disclosure": "If a live service is approved later, task titles would leave this device.",
        "env_key": "ORION_TASKS_TOKEN",
    },
    {
        "id": "notes",
        "label": "External notes",
        "category": "work",
        "permission": "Would sync external notes only after a specific service is approved.",
        "privacy": "Local notes and knowledge search stay available when this connector is off.",
        "disclosure": "If a live service is approved later, note titles would leave this device.",
        "env_key": "ORION_NOTES_TOKEN",
    },
)

INTEGRATION_IDS = tuple(item["id"] for item in INTEGRATION_CATALOG)
LIVE_CONNECTORS: frozenset[str] = frozenset()


class IntegrationSettingsError(ValueError):
    """Raised when an integration payload cannot be applied."""


@dataclass
class IntegrationRegistry:
    """Enablement, status, and OS-stored credentials for candidate connectors."""

    memory: Any
    secrets: SecretBackend = field(default_factory=MemorySecretBackend)
    index_path: Optional[Path] = None
    _masks: dict[str, str] = field(default_factory=dict)

    @classmethod
    def system(cls, memory, index_path: Path) -> "IntegrationRegistry":
        backend: SecretBackend = MemorySecretBackend()
        try:
            import sys

            if sys.platform == "win32":
                backend = WinCredSecretBackend("ORION:integration:")
        except Exception:
            backend = MemorySecretBackend()
        registry = cls(memory=memory, secrets=backend, index_path=index_path)
        registry.load()
        return registry

    def load(self) -> None:
        self._masks = {}
        if self.index_path is None or not self.index_path.is_file():
            return
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for item in payload.get("connectors") or []:
            if not isinstance(item, dict):
                continue
            connector_id = str(item.get("id") or "")
            if connector_id in INTEGRATION_IDS:
                self._masks[connector_id] = str(item.get("mask") or "••••")

    def save(self) -> None:
        if self.index_path is None:
            return
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "connectors": [
                {"id": connector_id, "mask": mask}
                for connector_id, mask in self._masks.items()
            ]
        }
        self.index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def is_enabled(self, integration_id: str) -> bool:
        if integration_id not in INTEGRATION_IDS:
            return False
        return self.memory.get_app_setting(f"integration_enabled_{integration_id}") == "1"

    def may_use(self, integration_id: str) -> bool:
        """Live adapters only. Candidate connectors never send data."""
        return self.is_enabled(integration_id) and integration_id in LIVE_CONNECTORS

    def has_credential(self, integration_id: str) -> bool:
        if integration_id not in INTEGRATION_IDS:
            return False
        return bool(self.secrets.get(integration_id))

    def account_label(self, integration_id: str) -> str:
        return sanitize_label(self.memory.get_app_setting(f"integration_account_{integration_id}") or "")

    def status_for(self, integration_id: str) -> tuple[str, str]:
        if not self.is_enabled(integration_id):
            return "disabled", "Connector is off. Local features stay available."
        if not self.has_credential(integration_id):
            return "missing-credential", "No credential stored. Add one after a service is approved."
        if integration_id not in LIVE_CONNECTORS:
            return (
                "awaiting-approval",
                "Credential stored, but this service is not approved yet. Nothing is sent.",
            )
        return "ready", "Connector is enabled."

    def snapshot(self) -> list[dict[str, Any]]:
        rows = []
        for item in INTEGRATION_CATALOG:
            connector_id = item["id"]
            status, reason = self.status_for(connector_id)
            rows.append(
                {
                    "id": connector_id,
                    "label": item["label"],
                    "category": item["category"],
                    "enabled": self.is_enabled(connector_id),
                    "status": status,
                    "reason": reason,
                    "has_credential": self.has_credential(connector_id),
                    "mask": self._masks.get(connector_id, "") if self.has_credential(connector_id) else "",
                    "account_label": self.account_label(connector_id),
                    "permission": item["permission"],
                    "privacy": item["privacy"],
                    "disclosure": item["disclosure"],
                    "live": connector_id in LIVE_CONNECTORS,
                }
            )
        return rows

    def apply(self, payload: Any) -> list[dict[str, Any]]:
        updates: dict[str, tuple[Optional[bool], Optional[str]]] = {}
        if payload is None:
            return self.snapshot()
        if isinstance(payload, Mapping):
            for name, item in payload.items():
                self._merge_item(updates, str(name).strip().lower(), item)
        elif isinstance(payload, list):
            for item in payload:
                if not isinstance(item, Mapping):
                    raise IntegrationSettingsError("Integration list is invalid.")
                self._merge_item(updates, str(item.get("id") or "").strip().lower(), item)
        else:
            raise IntegrationSettingsError("Integration enablement is invalid.")
        for connector_id, (enabled, label) in updates.items():
            if enabled is not None:
                self.memory.set_app_setting(
                    f"integration_enabled_{connector_id}",
                    "1" if enabled else "0",
                )
            if label is not None:
                if label:
                    self.memory.set_app_setting(f"integration_account_{connector_id}", label)
                else:
                    self.memory.delete_app_setting(f"integration_account_{connector_id}")
        return self.snapshot()

    def _merge_item(
        self,
        updates: dict[str, tuple[Optional[bool], Optional[str]]],
        connector_id: str,
        item: Any,
    ) -> None:
        if connector_id not in INTEGRATION_IDS:
            raise IntegrationSettingsError(f"Unknown integration '{connector_id}'.")
        if item is None or isinstance(item, (bool, int, str)):
            updates[connector_id] = (_as_bool(item), None)
            return
        if not isinstance(item, Mapping):
            raise IntegrationSettingsError("Integration entry is invalid.")
        for key in item:
            if str(key).lower() in {"secret", "token", "password", "credential", "api_key"}:
                raise IntegrationSettingsError("Integration settings cannot include credential fields.")
        enabled = item.get("enabled")
        label_raw = item.get("account_label")
        label = None if label_raw is None else sanitize_label(label_raw, limit=80)
        updates[connector_id] = (
            None if enabled is None else _as_bool(enabled),
            label,
        )

    def set_secret(self, integration_id: str, secret: str) -> list[dict[str, Any]]:
        connector_id = str(integration_id or "").strip().lower()
        if connector_id not in INTEGRATION_IDS:
            raise IntegrationSettingsError(f"Unknown integration '{integration_id}'.")
        text = (secret or "").strip()
        if not text:
            raise IntegrationSettingsError("Credential is empty.")
        self.secrets.put(connector_id, text)
        self._masks[connector_id] = mask_secret(text)
        self.save()
        return self.snapshot()

    def clear_secret(self, integration_id: str) -> list[dict[str, Any]]:
        connector_id = str(integration_id or "").strip().lower()
        if connector_id not in INTEGRATION_IDS:
            raise IntegrationSettingsError(f"Unknown integration '{integration_id}'.")
        self.secrets.delete(connector_id)
        self._masks.pop(connector_id, None)
        self.save()
        return self.snapshot()

    def reset(self) -> list[dict[str, Any]]:
        for connector_id in INTEGRATION_IDS:
            self.memory.delete_app_setting(f"integration_enabled_{connector_id}")
            self.memory.delete_app_setting(f"integration_account_{connector_id}")
        return self.snapshot()

    def hydrate_from_environment(self, environ: Mapping[str, str] | None = None) -> int:
        import os

        source = environ if environ is not None else os.environ
        added = 0
        for item in INTEGRATION_CATALOG:
            connector_id = item["id"]
            if self.has_credential(connector_id):
                continue
            secret = str(source.get(item["env_key"]) or "").strip()
            if not secret:
                continue
            self.set_secret(connector_id, secret)
            added += 1
        return added


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


