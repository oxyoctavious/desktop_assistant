"""Provider API-key vault: OS credential storage, import, and rotation order.

Secrets never go in SQLite, logs, or renderer payloads — only a mask and id.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import json
import re
import uuid
from typing import Iterable, Mapping, Optional, Protocol

from luna.config import LunaConfig

_PROVIDER_ALIASES = {
    "openai": "openai",
    "gemini": "gemini",
    "huggingface": "huggingface",
    "hf": "huggingface",
    "huggingfacehub": "huggingface",
    "nvidia": "nvidia",
    "nim": "nvidia",
    "nvcf": "nvidia",
    "groq": "groq",
}


class SecretBackend(Protocol):
    def put(self, key_id: str, secret: str) -> None: ...
    def get(self, key_id: str) -> Optional[str]: ...
    def delete(self, key_id: str) -> None: ...


class MemorySecretBackend:
    """In-process secret store for tests and non-Windows fallback."""

    def __init__(self) -> None:
        self._secrets: dict[str, str] = {}

    def put(self, key_id: str, secret: str) -> None:
        self._secrets[key_id] = secret

    def get(self, key_id: str) -> Optional[str]:
        return self._secrets.get(key_id)

    def delete(self, key_id: str) -> None:
        self._secrets.pop(key_id, None)


class WinCredSecretBackend:
    """Windows Credential Manager generic credentials named ORION:api-key:<id>."""

    TARGET_PREFIX = "ORION:api-key:"

    def __init__(self, target_prefix: str | None = None) -> None:
        self.target_prefix = target_prefix or self.TARGET_PREFIX

    def put(self, key_id: str, secret: str) -> None:
        import win32cred

        blob = secret.encode("utf-16-le")
        win32cred.CredWrite(
            {
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": self.target_prefix + key_id,
                "UserName": "orion",
                "CredentialBlob": blob,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            },
            0,
        )

    def get(self, key_id: str) -> Optional[str]:
        import win32cred

        try:
            cred = win32cred.CredRead(
                self.target_prefix + key_id, win32cred.CRED_TYPE_GENERIC, 0
            )
        except Exception:
            return None
        blob = cred.get("CredentialBlob") or b""
        if isinstance(blob, str):
            return blob
        try:
            return blob.decode("utf-16-le").rstrip("\x00")
        except Exception:
            return blob.decode("utf-8", "replace").rstrip("\x00")

    def delete(self, key_id: str) -> None:
        import win32cred

        try:
            win32cred.CredDelete(self.target_prefix + key_id, win32cred.CRED_TYPE_GENERIC, 0)
        except Exception:
            pass


def mask_secret(secret: str) -> str:
    text = (secret or "").strip()
    if not text:
        return "••••"
    if len(text) <= 8:
        return "•" * max(4, len(text) - 2) + text[-2:]
    return text[:4] + "…" + text[-4:]


def normalize_provider(name: str) -> Optional[str]:
    key = (name or "").strip().lower()
    return _PROVIDER_ALIASES.get(key)


def parse_key_import(text: str) -> list[tuple[str, str, str]]:
    """Parse .env, KEY=value, or JSON into (provider, secret, label) triples.

    Secrets are returned to the caller for one-shot storage; do not log them.
    """
    raw = (text or "").strip()
    if not raw:
        return []
    if raw[0] in "{[":
        return _parse_json_import(raw)
    return _parse_env_import(raw)


def _parse_json_import(raw: str) -> list[tuple[str, str, str]]:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return []
    found: list[tuple[str, str, str]] = []
    if isinstance(payload, list):
        for item in payload:
            found.extend(_coerce_json_item(item))
        return found
    if not isinstance(payload, dict):
        return []
    for name, value in payload.items():
        provider = normalize_provider(str(name))
        if provider is None:
            continue
        if isinstance(value, str):
            secret = value.strip()
            if secret:
                found.append((provider, secret, f"{provider}-imported"))
        elif isinstance(value, list):
            for index, item in enumerate(value, start=1):
                found.extend(_coerce_json_item(item, provider, index))
    return found


def _coerce_json_item(
    item: object, provider: Optional[str] = None, index: int = 1
) -> list[tuple[str, str, str]]:
    if isinstance(item, str):
        if provider is None:
            return []
        secret = item.strip()
        return [(provider, secret, f"{provider}-{index}")] if secret else []
    if not isinstance(item, dict):
        return []
    prov = normalize_provider(str(item.get("provider") or provider or ""))
    secret = str(item.get("key") or item.get("secret") or item.get("value") or "").strip()
    label = str(item.get("label") or "").strip() or f"{prov or 'key'}-{index}"
    if prov and secret:
        return [(prov, secret, label)]
    return []


def _parse_env_import(raw: str) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    numbered = re.compile(
        r"^(?P<prefix>OPENAI|GEMINI|NVIDIA|GROQ|HUGGINGFACE|HF)(?:_API)?_KEY_?(?P<n>\d+)$",
        re.IGNORECASE,
    )
    csv_names = re.compile(
        r"^(?P<prefix>OPENAI|GEMINI|NVIDIA|GROQ|HUGGINGFACE|HF)(?:_API)?_KEYS$",
        re.IGNORECASE,
    )
    singles = {
        "OPENAI_API_KEY": "openai",
        "GEMINI_API_KEY": "gemini",
        "NVIDIA_API_KEY": "nvidia",
        "NVCF_API_KEY": "nvidia",
        "GROQ_API_KEY": "groq",
        "HF_TOKEN": "huggingface",
        "HUGGINGFACEHUB_API_TOKEN": "huggingface",
        "HUGGINGFACE_API_KEY": "huggingface",
    }
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, value = stripped.split("=", 1)
        name = name.strip().upper()
        value = value.strip().strip('"').strip("'")
        if not value:
            continue
        csv_match = csv_names.match(name)
        if csv_match:
            provider = normalize_provider(csv_match.group("prefix"))
            if provider is None:
                continue
            for index, part in enumerate(value.split(","), start=1):
                secret = part.strip()
                if secret:
                    found.append((provider, secret, f"{provider}-{index}"))
            continue
        num_match = numbered.match(name)
        if num_match:
            provider = normalize_provider(num_match.group("prefix"))
            if provider and value:
                found.append((provider, value, f"{provider}-{num_match.group('n')}"))
            continue
        provider = singles.get(name)
        if provider:
            found.append((provider, value, f"{provider}-env"))
    return found


def config_env_keys(config: LunaConfig) -> list[tuple[str, str, str]]:
    mapping = (
        ("openai", config.openai_api_key),
        ("gemini", config.gemini_api_key),
        ("huggingface", config.hf_token),
        ("nvidia", config.nvidia_api_key),
        ("groq", config.groq_api_key),
    )
    found: list[tuple[str, str, str]] = []
    for provider, secret in mapping:
        if secret:
            found.append((provider, secret, f"{provider}-env"))
    return found


@dataclass
class KeyRecord:
    id: str
    provider: str
    label: str
    mask: str
    enabled: bool = True
    order: int = 0

    def public_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "provider": self.provider,
            "label": self.label,
            "mask": self.mask,
            "enabled": self.enabled,
            "order": self.order,
        }


@dataclass
class ApiKeyVault:
    index_path: Path
    secrets: SecretBackend = field(default_factory=MemorySecretBackend)
    _records: list[KeyRecord] = field(default_factory=list)

    @classmethod
    def system(cls, index_path: Path) -> "ApiKeyVault":
        backend: SecretBackend = MemorySecretBackend()
        try:
            import sys

            if sys.platform == "win32":
                backend = WinCredSecretBackend()
        except Exception:
            backend = MemorySecretBackend()
        vault = cls(index_path=index_path, secrets=backend)
        vault.load()
        return vault

    def load(self) -> None:
        if not self.index_path.is_file():
            self._records = []
            return
        try:
            payload = json.loads(self.index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._records = []
            return
        records = []
        for item in payload.get("keys") or []:
            if not isinstance(item, dict):
                continue
            provider = normalize_provider(str(item.get("provider") or ""))
            key_id = str(item.get("id") or "").strip()
            if not provider or not key_id:
                continue
            records.append(
                KeyRecord(
                    id=key_id,
                    provider=provider,
                    label=str(item.get("label") or provider),
                    mask=str(item.get("mask") or "••••"),
                    enabled=bool(item.get("enabled", True)),
                    order=int(item.get("order") or 0),
                )
            )
        self._records = records

    def save(self) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"keys": [record.public_dict() for record in self._ordered()]}
        self.index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _ordered(self) -> list[KeyRecord]:
        return sorted(self._records, key=lambda item: (item.provider, item.order, item.label))

    def public_records(self) -> list[dict[str, object]]:
        return [record.public_dict() for record in self._ordered()]

    def add(self, provider: str, secret: str, label: str = "") -> KeyRecord:
        prov = normalize_provider(provider)
        secret = (secret or "").strip()
        if prov is None:
            raise ValueError("Unknown provider.")
        if not secret:
            raise ValueError("API key is empty.")
        if any(self.secrets.get(record.id) == secret for record in self._records):
            existing = next(record for record in self._records if self.secrets.get(record.id) == secret)
            return existing
        order = 1 + max((item.order for item in self._records if item.provider == prov), default=-1)
        record = KeyRecord(
            id=str(uuid.uuid4()),
            provider=prov,
            label=(label or f"{prov}-{order + 1}").strip(),
            mask=mask_secret(secret),
            enabled=True,
            order=order,
        )
        self.secrets.put(record.id, secret)
        self._records.append(record)
        self.save()
        return record

    def delete(self, key_id: str) -> bool:
        before = len(self._records)
        self._records = [record for record in self._records if record.id != key_id]
        if len(self._records) == before:
            return False
        self.secrets.delete(key_id)
        self.save()
        return True

    def set_enabled(self, key_id: str, enabled: bool) -> Optional[KeyRecord]:
        for record in self._records:
            if record.id == key_id:
                record.enabled = bool(enabled)
                self.save()
                return record
        return None

    def import_pairs(self, pairs: Iterable[tuple[str, str, str]]) -> int:
        added = 0
        for provider, secret, label in pairs:
            before = {record.id for record in self._records}
            record = self.add(provider, secret, label)
            if record.id not in before:
                added += 1
        return added

    def import_text(self, text: str) -> int:
        return self.import_pairs(parse_key_import(text))

    def import_from_config(self, config: LunaConfig, *, only_if_empty: bool = True) -> int:
        if only_if_empty and self._records:
            return 0
        return self.import_pairs(config_env_keys(config))

    def import_from_environ(self, environ: Optional[Mapping[str, str]] = None) -> int:
        import os

        source = environ if environ is not None else os.environ
        lines = []
        for name, value in source.items():
            upper = name.upper()
            if not value:
                continue
            if any(token in upper for token in ("API_KEY", "API_KEYS", "HF_TOKEN", "HUGGINGFACE")):
                lines.append(f"{name}={value}")
        return self.import_text("\n".join(lines))

    def hydrate_from_environment(self, config: LunaConfig) -> int:
        """One-time import of .env / process environment when the vault is empty."""
        if self._records:
            return 0
        added = self.import_from_config(config, only_if_empty=False)
        added += self.import_from_environ()
        return added

    def enabled_secrets(self, provider: str) -> list[str]:
        prov = normalize_provider(provider) or provider
        secrets: list[str] = []
        for record in self._ordered():
            if record.provider != prov or not record.enabled:
                continue
            secret = self.secrets.get(record.id)
            if secret:
                secrets.append(secret)
        return secrets

    def secret_for(self, key_id: str) -> Optional[str]:
        return self.secrets.get(key_id)


def keys_for_provider(
    vault: Optional[ApiKeyVault],
    provider: str,
    fallback: Optional[str],
) -> list[str]:
    """Enabled vault secrets first, then a single env/config fallback."""
    ordered: list[str] = []
    if vault is not None:
        ordered.extend(vault.enabled_secrets(provider))
    fallback_key = (fallback or "").strip()
    if fallback_key and fallback_key not in ordered:
        ordered.append(fallback_key)
    return ordered
