"""SQLite-backed sliding-window memory, response cache, and token usage tracker."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import sqlite3
import time
from typing import Dict, List, Optional


@dataclass(frozen=True)
class UsageSummary:
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    cache_hits: int
    llm_calls: int


class MemoryStore:
    """Stores bounded conversation turns, cached AI replies, and token metrics."""

    def __init__(self, db_path: Path, max_history_turns: int = 6) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_history_turns = max_history_turns
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS response_cache (
                    query_hash TEXT PRIMARY KEY,
                    normalized_query TEXT NOT NULL,
                    response_text TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usage_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    cached_hit INTEGER NOT NULL,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    fact_text TEXT NOT NULL UNIQUE,
                    keywords TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )

    @staticmethod
    def normalize_query(query: str) -> str:
        return " ".join(query.strip().lower().split())

    @classmethod
    def _hash_query(cls, query: str) -> str:
        return hashlib.sha256(cls.normalize_query(query).encode("utf-8")).hexdigest()

    def add_turn(self, user_text: str, assistant_text: str) -> None:
        now = time.time()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                ("user", user_text, now),
            )
            conn.execute(
                "INSERT INTO messages (role, content, created_at) VALUES (?, ?, ?)",
                ("assistant", assistant_text, now),
            )
            # Prune old rows beyond 2 * max_history_turns messages to keep DB small
            keep_count = max(2, self.max_history_turns * 2)
            conn.execute(
                """
                DELETE FROM messages
                WHERE id NOT IN (
                    SELECT id FROM messages ORDER BY id DESC LIMIT ?
                )
                """,
                (keep_count,),
            )

    def get_recent_messages(self) -> List[Dict[str, str]]:
        keep_count = max(2, self.max_history_turns * 2)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content FROM (
                    SELECT id, role, content FROM messages ORDER BY id DESC LIMIT ?
                ) sub ORDER BY id ASC
                """,
                (keep_count,),
            ).fetchall()
        return [{"role": role, "content": content} for role, content in rows]

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM messages")

    def get_cached_response(self, query: str) -> Optional[str]:
        q_hash = self._hash_query(query)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_text FROM response_cache WHERE query_hash = ?",
                (q_hash,),
            ).fetchone()
        return row[0] if row else None

    def cache_response(self, query: str, response_text: str) -> None:
        norm = self.normalize_query(query)
        q_hash = self._hash_query(query)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO response_cache (query_hash, normalized_query, response_text, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(query_hash) DO UPDATE SET
                    response_text = excluded.response_text,
                    created_at = excluded.created_at
                """,
                (q_hash, norm, response_text, time.time()),
            )

    def record_usage(
        self,
        provider: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        cached_hit: bool = False,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO usage_stats
                    (provider, model, prompt_tokens, completion_tokens, cached_hit, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (provider, model, prompt_tokens, completion_tokens, int(cached_hit), time.time()),
            )

    def get_usage_summary(self) -> UsageSummary:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(prompt_tokens), 0),
                    COALESCE(SUM(completion_tokens), 0),
                    COALESCE(SUM(cached_hit), 0),
                    COALESCE(SUM(CASE WHEN cached_hit = 0 THEN 1 ELSE 0 END), 0)
                FROM usage_stats
                """
            ).fetchone()
        prompt_t, comp_t, cache_hits, llm_calls = row
        return UsageSummary(
            prompt_tokens=int(prompt_t),
            completion_tokens=int(comp_t),
            total_tokens=int(prompt_t) + int(comp_t),
            cache_hits=int(cache_hits),
            llm_calls=int(llm_calls),
        )

    # --- Long-Term Fact Memory ---

    @staticmethod
    def _extract_keywords(text: str) -> set[str]:
        stop = {
            "the", "is", "are", "a", "an", "and", "or", "to", "in", "of", "for",
            "on", "my", "i", "that", "this", "it", "am", "what", "who", "do", "you",
            "remember", "about", "me", "with", "use", "prefer",
        }
        tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
        return {t for t in tokens if len(t) > 1 and t not in stop}

    def save_fact(self, fact_text: str) -> str:
        clean = " ".join(fact_text.strip().split())
        if not clean:
            return "Please specify something to remember."
        kw = " ".join(sorted(self._extract_keywords(clean)))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO facts (fact_text, keywords, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(fact_text) DO UPDATE SET
                    keywords = excluded.keywords,
                    updated_at = excluded.updated_at
                """,
                (clean, kw, time.time()),
            )
        return f"Remembered: {clean}"

    def recall_facts(self, query: str, limit: int = 3) -> List[str]:
        q_kw = self._extract_keywords(query)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT fact_text, keywords FROM facts ORDER BY updated_at DESC"
            ).fetchall()
        if not rows:
            return []
        if not q_kw:
            return [r[0] for r in rows[:limit]]

        scored: List[tuple[int, str]] = []
        for fact_text, kw_str in rows:
            fact_kw = set(kw_str.split()) if kw_str else self._extract_keywords(fact_text)
            overlap = len(q_kw & fact_kw)
            if overlap > 0:
                scored.append((overlap, fact_text))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [item[1] for item in scored[:limit]]

    def list_facts(self) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT fact_text FROM facts ORDER BY updated_at DESC").fetchall()
        return [r[0] for r in rows]

    def forget_fact(self, keyword: str) -> int:
        needle = f"%{keyword.strip().lower()}%"
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM facts WHERE LOWER(fact_text) LIKE ?", (needle,))
            return int(cur.rowcount or 0)
