"""Provider-neutral source badges for assistant answers. Never embed executable content."""

from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Optional


ALLOWED_KINDS = (
    "local_file",
    "knowledge",
    "web",
    "provider",
    "cache",
    "memory",
)

KIND_LABELS = {
    "local_file": "FILE",
    "knowledge": "NOTES",
    "web": "WEB",
    "provider": "MODEL",
    "cache": "CACHE",
    "memory": "MEMORY",
}

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_UNSAFE_SCHEME = re.compile(r"(javascript|data|vbscript)\s*:", re.IGNORECASE)


def sanitize_label(value: Any, limit: int = 80) -> str:
    text = re.sub(r"<[^>]*>", "", str(value or ""))
    text = _CONTROL.sub("", text).replace("<", "").replace(">", "")
    text = _UNSAFE_SCHEME.sub("", text)
    text = " ".join(text.split())
    return text[:limit].strip()


def make_source(kind: str, title: str = "", origin: str = "") -> dict[str, str]:
    clean_kind = kind.strip().lower() if isinstance(kind, str) else ""
    if clean_kind not in ALLOWED_KINDS:
        clean_kind = "provider"
    title_text = sanitize_label(title)
    if clean_kind == "local_file":
        title_text = sanitize_label(Path(title_text).name if title_text else "")
    return {
        "kind": clean_kind,
        "label": KIND_LABELS[clean_kind],
        "title": title_text,
        "origin": sanitize_label(origin, limit=40),
    }


def merge_sources(*groups: Iterable[Mapping[str, Any]] | None) -> tuple[dict[str, str], ...]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for group in groups:
        if not group:
            continue
        for item in group:
            badge = sanitize_source(item)
            if badge is None:
                continue
            key = (badge["kind"], badge["title"])
            if key in seen:
                continue
            seen.add(key)
            out.append(badge)
    return tuple(out)


def sanitize_source(item: Any) -> Optional[dict[str, str]]:
    if not isinstance(item, Mapping):
        return None
    kind = str(item.get("kind") or "").strip().lower()
    if kind not in ALLOWED_KINDS:
        return None
    return make_source(kind, item.get("title") or "", item.get("origin") or "")


def sanitize_source_list(payload: Any) -> list[dict[str, str]]:
    if not isinstance(payload, (list, tuple)):
        return []
    return [item for item in (sanitize_source(raw) for raw in payload) if item]


def sources_for_tool(action: str, arguments: Optional[Mapping[str, Any]] = None) -> tuple[dict[str, str], ...]:
    args = arguments or {}
    if action == "web_lookup":
        return (make_source("web", "DuckDuckGo", "web_lookup"),)
    if action in (
        "read_safe_file",
        "read_office_document",
        "prepare_office_document",
        "write_office_document",
    ):
        name = str(args.get("filename") or "")
        return (make_source("local_file", name, action),)
    if action == "read_note":
        return (make_source("knowledge", str(args.get("title") or "note"), "note"),)
    return ()


def knowledge_sources(filenames: Iterable[str]) -> tuple[dict[str, str], ...]:
    return merge_sources(make_source("knowledge", name) for name in filenames)


def memory_source() -> dict[str, str]:
    return make_source("memory", "saved facts")


def cache_source() -> dict[str, str]:
    return make_source("cache", "cached reply")


def provider_source(provider: str, model: str = "") -> Optional[dict[str, str]]:
    name = (provider or "").strip().lower()
    if name in ("", "none", "offline", "cache"):
        return None
    title = f"{name}/{model}" if model and model not in ("none", "local") else name
    return make_source("provider", title, name)
