"""Integration settings framework: toggles, status, secrets, local independence."""

import pytest

from luna.api_keys import MemorySecretBackend
from luna.config import LunaConfig
from luna.integrations import INTEGRATION_IDS, IntegrationRegistry, IntegrationSettingsError
from luna.memory import MemoryStore
from main import LunaAssistant


def _registry(tmp_path) -> IntegrationRegistry:
    memory = MemoryStore(tmp_path / "luna.db")
    return IntegrationRegistry(
        memory=memory,
        secrets=MemorySecretBackend(),
        index_path=tmp_path / "integration_index.json",
    )


def test_catalog_starts_disabled_and_does_not_go_live(tmp_path):
    registry = _registry(tmp_path)
    snap = registry.snapshot()
    ids = {item["id"] for item in snap}
    assert ids == set(INTEGRATION_IDS)
    assert all(item["enabled"] is False for item in snap)
    assert all(item["status"] == "disabled" for item in snap)
    assert all(item["live"] is False for item in snap)
    assert all(not registry.may_use(item["id"]) for item in snap)
    assert all("secret" not in item for item in snap)


def test_enable_without_credential_and_awaiting_approval(tmp_path):
    registry = _registry(tmp_path)
    registry.apply({"calendar": True, "mail": False})
    calendar = next(item for item in registry.snapshot() if item["id"] == "calendar")
    mail = next(item for item in registry.snapshot() if item["id"] == "mail")
    assert calendar["enabled"] is True
    assert calendar["status"] == "missing-credential"
    assert "approved" in calendar["reason"].lower() or "credential" in calendar["reason"].lower()
    assert mail["enabled"] is False
    assert registry.may_use("calendar") is False

    registry.set_secret("calendar", "cal-secret-value")
    calendar = next(item for item in registry.snapshot() if item["id"] == "calendar")
    assert calendar["has_credential"] is True
    assert calendar["status"] == "awaiting-approval"
    assert "not approved" in calendar["reason"].lower()
    assert "cal-secret-value" not in str(calendar)
    assert calendar["mask"]
    assert registry.may_use("calendar") is False

    index = (tmp_path / "integration_index.json").read_text(encoding="utf-8")
    assert "cal-secret-value" not in index


def test_settings_reject_secrets_and_unknown_ids(tmp_path):
    registry = _registry(tmp_path)
    with pytest.raises(IntegrationSettingsError, match="credential"):
        registry.apply([{"id": "calendar", "enabled": True, "secret": "nope"}])
    with pytest.raises(IntegrationSettingsError, match="Unknown"):
        registry.apply({"slack": True})
    assert registry.is_enabled("calendar") is False


def test_disable_leaves_local_tasks_and_notes_working(tmp_path):
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=tmp_path / "notes")
    assistant = LunaAssistant(config=cfg)
    assistant.apply_provider_settings(
        {
            "integrations": [
                {"id": "tasks", "enabled": False, "account_label": "Work board"},
                {"id": "notes", "enabled": False},
                {"id": "calendar", "enabled": True, "account_label": "Home <b>cal"},
            ]
        }
    )
    snapshot = assistant.provider_settings_snapshot()
    assert "integrations" in snapshot
    calendar = next(item for item in snapshot["integrations"] if item["id"] == "calendar")
    assert calendar["enabled"] is True
    assert "<" not in calendar["account_label"]
    assert assistant.integrations.may_use("calendar") is False

    added = assistant.handle_input("add task Buy milk")
    listed = assistant.handle_input("list tasks")
    note = assistant.handle_input("save note study: Review dataclasses")
    read = assistant.handle_input("read note study")
    assert "Buy milk" in added.text
    assert "Buy milk" in listed.text
    assert "Saved note" in note.text
    assert "Review dataclasses" in read.text
    assert "sk-" not in str(snapshot)
    assert all("secret" not in item for item in snapshot["integrations"])

    assistant.integrations.set_secret("calendar", "super-secret-token")
    public = assistant.provider_settings_snapshot()
    assert "super-secret-token" not in str(public)
    with assistant.memory._connect() as conn:
        values = [row[0] for row in conn.execute("SELECT setting_value FROM app_settings").fetchall()]
    assert "super-secret-token" not in values

    reset = assistant.reset_provider_settings()
    calendar = next(item for item in reset["integrations"] if item["id"] == "calendar")
    assert calendar["enabled"] is False
    assert assistant.integrations.has_credential("calendar") is True


def test_env_hydrate_stores_mask_only(tmp_path):
    registry = _registry(tmp_path)
    added = registry.hydrate_from_environment({"ORION_MAIL_TOKEN": "mail-secret"})
    assert added == 1
    mail = next(item for item in registry.snapshot() if item["id"] == "mail")
    assert mail["has_credential"] is True
    assert "mail-secret" not in str(mail)
    assert registry.hydrate_from_environment({"ORION_MAIL_TOKEN": "mail-secret"}) == 0
