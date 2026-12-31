"""API-key import, masking, vault storage, and rotation."""

from pathlib import Path
import sys
import types

from luna.ai.resilience import ProviderRetryPolicy
from luna.api_keys import (
    ApiKeyVault,
    MemorySecretBackend,
    WinCredSecretBackend,
    mask_secret,
    parse_key_import,
)
from luna.brain import LunaBrain
from luna.config import LunaConfig
from luna.memory import MemoryStore
from tests.test_provider_resilience import SequenceProviderAdapter, StatusError
from luna.ai import ProviderResponse


def test_mask_never_contains_full_secret():
    secret = "sk-abcdefghijklmnopqrstuvwxyz"
    mask = mask_secret(secret)
    assert secret not in mask
    assert mask.startswith("sk-a")
    assert mask.endswith("wxyz")


def test_parse_env_numbered_csv_and_json():
    env_text = "\n".join(
        [
            "OPENAI_API_KEY_1=sk-one",
            "OPENAI_API_KEY_2=sk-two",
            "GROQ_API_KEYS=gsk-a,gsk-b",
            "NVIDIA_API_KEY=nvapi-solo",
        ]
    )
    parsed = parse_key_import(env_text)
    secrets = [item[1] for item in parsed]
    assert secrets == ["sk-one", "sk-two", "gsk-a", "gsk-b", "nvapi-solo"]
    assert {item[0] for item in parsed} == {"openai", "groq", "nvidia"}

    json_text = '{"openai": ["sk-json"], "groq": [{"label": "prod", "key": "gsk-json"}]}'
    json_parsed = parse_key_import(json_text)
    assert ("openai", "sk-json", "openai-1") in json_parsed
    assert any(item[1] == "gsk-json" and item[0] == "groq" for item in json_parsed)


def test_vault_stores_secret_outside_index(tmp_path):
    vault = ApiKeyVault(tmp_path / "api_key_index.json", MemorySecretBackend())
    record = vault.add("openai", "sk-secret-value", "primary")
    public = record.public_dict()
    assert "sk-secret-value" not in str(public)
    index_text = Path(tmp_path / "api_key_index.json").read_text(encoding="utf-8")
    assert "sk-secret-value" not in index_text
    assert vault.enabled_secrets("openai") == ["sk-secret-value"]
    vault.set_enabled(record.id, False)
    assert vault.enabled_secrets("openai") == []
    vault.set_enabled(record.id, True)
    vault.delete(record.id)
    assert vault.enabled_secrets("openai") == []


def test_windows_vault_writes_unicode_blob(monkeypatch):
    written = {}
    fake_win32cred = types.ModuleType("win32cred")
    fake_win32cred.CRED_TYPE_GENERIC = 1
    fake_win32cred.CRED_PERSIST_LOCAL_MACHINE = 2
    fake_win32cred.CredWrite = lambda payload, flags: written.update(payload)
    monkeypatch.setitem(sys.modules, "win32cred", fake_win32cred)

    WinCredSecretBackend().put("openai-1", "sk-secret")

    assert written["CredentialBlob"] == "sk-secret"


def test_import_dedupes_and_env_compat(tmp_path):
    vault = ApiKeyVault(tmp_path / "api_key_index.json", MemorySecretBackend())
    added = vault.import_text("OPENAI_API_KEYS=sk-a,sk-a,sk-b")
    assert added == 2
    assert vault.enabled_secrets("openai") == ["sk-a", "sk-b"]


def test_retry_policy_flags_key_failures():
    policy = ProviderRetryPolicy()
    assert policy.is_key_failure(StatusError(401))
    assert policy.is_key_failure(StatusError(429))
    assert policy.is_key_failure(RuntimeError("Incorrect API key provided"))
    assert not policy.is_key_failure(StatusError(503))


def test_brain_rotates_to_next_key_on_quota(tmp_path):
    vault = ApiKeyVault(tmp_path / "api_key_index.json", MemorySecretBackend())
    vault.add("nvidia", "nvidia-dead", "old")
    vault.add("nvidia", "nvidia-live", "new")
    cfg = LunaConfig(
        llm_provider="nvidia",
        llm_model="nvidia/nemotron-3-ultra-550b-a55b",
        nvidia_api_key="nvidia-dead",
        provider_max_attempts=1,
        db_path=tmp_path / "luna.db",
    )
    adapter = SequenceProviderAdapter(
        [
            StatusError(429),
            ProviderResponse(text="Rotated reply", prompt_tokens=2, completion_tokens=2),
        ]
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        provider_adapter=adapter,
        key_vault=vault,
    )
    reply = brain.ask("Need a live key")
    assert reply.text == "Rotated reply"
    assert [call.api_key for call in adapter.calls] == ["nvidia-dead", "nvidia-live"]


def test_env_fallback_still_works_without_vault(tmp_path):
    cfg = LunaConfig(
        llm_provider="groq",
        groq_api_key="groq-env",
        db_path=tmp_path / "luna.db",
    )
    adapter = SequenceProviderAdapter(
        [ProviderResponse(text="Env key", prompt_tokens=1, completion_tokens=1)]
    )
    brain = LunaBrain(
        config=cfg,
        memory=MemoryStore(db_path=cfg.db_path),
        provider_adapter=adapter,
    )
    reply = brain.ask("Use env")
    assert reply.text == "Env key"
    assert adapter.calls[0].api_key == "groq-env"
