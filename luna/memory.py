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


@dataclass(frozen=True)
class BudgetStatus:
    session_tokens: int
    session_limit: int
    daily_tokens: int
    daily_limit: int
    allowed: bool
    reason: str


@dataclass(frozen=True)
class MemoryFact:
    id: int
    text: str
    context: str
    source: str
    updated_at: float


class MemoryStore:
    """Stores bounded conversation turns, cached AI replies, and token metrics."""

    def __init__(self, db_path: Path, max_history_turns: int = 10) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_history_turns = max_history_turns
        self.session_started_at = time.time()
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
                    context TEXT NOT NULL DEFAULT 'general',
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS response_cache (
                    query_hash TEXT NOT NULL,
                    normalized_query TEXT NOT NULL,
                    response_text TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    context TEXT NOT NULL DEFAULT 'general',
                    PRIMARY KEY(query_hash, context)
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
                    fact_text TEXT NOT NULL,
                    keywords TEXT NOT NULL,
                    updated_at REAL NOT NULL,
                    context TEXT NOT NULL DEFAULT 'general',
                    source TEXT NOT NULL DEFAULT 'explicit_user',
                    UNIQUE(fact_text, context)
                );
                CREATE TABLE IF NOT EXISTS app_settings (
                    setting_key TEXT PRIMARY KEY,
                    setting_value TEXT NOT NULL
                );
                """
            )
            message_columns = {row[1] for row in conn.execute("PRAGMA table_info(messages)")}
            if "context" not in message_columns:
                conn.execute("ALTER TABLE messages ADD COLUMN context TEXT NOT NULL DEFAULT 'general'")

            cache_columns = {row[1] for row in conn.execute("PRAGMA table_info(response_cache)")}
            if "context" not in cache_columns:
                conn.execute("ALTER TABLE response_cache RENAME TO response_cache_legacy")
                conn.execute(
                    """CREATE TABLE response_cache (
                        query_hash TEXT NOT NULL,
                        normalized_query TEXT NOT NULL,
                        response_text TEXT NOT NULL,
                        created_at REAL NOT NULL,
                        context TEXT NOT NULL DEFAULT 'general',
                        PRIMARY KEY(query_hash, context)
                    )"""
                )
                conn.execute(
                    """INSERT INTO response_cache
                       (query_hash, normalized_query, response_text, created_at, context)
                       SELECT query_hash, normalized_query, response_text, created_at, 'general'
                       FROM response_cache_legacy"""
                )
                conn.execute("DROP TABLE response_cache_legacy")

            fact_columns = {row[1] for row in conn.execute("PRAGMA table_info(facts)")}
            # Upgrade the old globally-unique fact table without discarding user facts.
            if "context" not in fact_columns:
                conn.execute("ALTER TABLE facts RENAME TO facts_legacy")
                conn.execute(
                    """CREATE TABLE facts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        fact_text TEXT NOT NULL,
                        keywords TEXT NOT NULL,
                        updated_at REAL NOT NULL,
                        context TEXT NOT NULL DEFAULT 'general',
                        source TEXT NOT NULL DEFAULT 'explicit_user',
                        UNIQUE(fact_text, context)
                    )"""
                )
                conn.execute(
                    """INSERT INTO facts (id, fact_text, keywords, updated_at, context, source)
                       SELECT id, fact_text, keywords, updated_at, 'general', 'explicit_user'
                       FROM facts_legacy"""
                )
                conn.execute("DROP TABLE facts_legacy")
            elif "source" not in fact_columns:
                conn.execute("ALTER TABLE facts ADD COLUMN source TEXT NOT NULL DEFAULT 'explicit_user'")

    @staticmethod
    def normalize_query(query: str) -> str:
        return " ".join(query.strip().lower().split())

    @classmethod
    def _hash_query(cls, query: str) -> str:
        return hashlib.sha256(cls.normalize_query(query).encode("utf-8")).hexdigest()

    def add_turn(self, user_text: str, assistant_text: str) -> None:
        now = time.time()
        context = self.current_context
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (role, content, context, created_at) VALUES (?, ?, ?, ?)",
                ("user", user_text, context, now),
            )
            conn.execute(
                "INSERT INTO messages (role, content, context, created_at) VALUES (?, ?, ?, ?)",
                ("assistant", assistant_text, context, now),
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
        context = self.current_context
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT role, content FROM (
                    SELECT id, role, content FROM messages
                    WHERE context = 'general' OR context = ?
                    ORDER BY id DESC LIMIT ?
                ) sub ORDER BY id ASC
                """,
                (context, keep_count),
            ).fetchall()
        return [{"role": role, "content": content} for role, content in rows]

    def clear_history(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM messages")

    def get_cached_response(self, query: str) -> Optional[str]:
        q_hash = self._hash_query(query)
        context = self.current_context
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_text FROM response_cache WHERE query_hash = ? AND context = ?",
                (q_hash, context),
            ).fetchone()
        return row[0] if row else None

    def cache_response(self, query: str, response_text: str) -> None:
        norm = self.normalize_query(query)
        q_hash = self._hash_query(query)
        context = self.current_context
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO response_cache
                    (query_hash, normalized_query, response_text, created_at, context)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(query_hash, context) DO UPDATE SET
                    response_text = excluded.response_text,
                    created_at = excluded.created_at
                """,
                (q_hash, norm, response_text, time.time(), context),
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

    def day_started_at(self, now_fn=time.time) -> float:
        now = float(now_fn())
        midnight = time.strftime("%Y-%m-%d", time.localtime(now))
        import datetime

        return datetime.datetime.strptime(midnight, "%Y-%m-%d").timestamp()

    def usage_rows(self, *, since: Optional[float] = None) -> list[dict]:
        sql = (
            "SELECT provider, model, prompt_tokens, completion_tokens, cached_hit "
            "FROM usage_stats"
        )
        args: list = []
        if since is not None:
            sql += " WHERE created_at >= ?"
            args.append(float(since))
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [
            {
                "provider": row[0],
                "model": row[1],
                "prompt_tokens": int(row[2]),
                "completion_tokens": int(row[3]),
                "cached_hit": bool(row[4]),
            }
            for row in rows
        ]

    def get_session_usage(self) -> tuple[int, int]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(prompt_tokens), 0),
                    COALESCE(SUM(completion_tokens), 0)
                FROM usage_stats
                WHERE created_at >= ? AND cached_hit = 0
                """,
                (self.session_started_at,),
            ).fetchone()
        return int(row[0]), int(row[1])

    def get_daily_usage(self, now_fn=time.time) -> tuple[int, int]:
        now = float(now_fn())
        midnight = time.strftime(
            "%Y-%m-%d",
            time.localtime(now),
        )
        import datetime

        day_start = datetime.datetime.strptime(midnight, "%Y-%m-%d").timestamp()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COALESCE(SUM(prompt_tokens), 0),
                    COALESCE(SUM(completion_tokens), 0)
                FROM usage_stats
                WHERE created_at >= ? AND cached_hit = 0
                """,
                (day_start,),
            ).fetchone()
        return int(row[0]), int(row[1])

    def get_budget_status(
        self,
        session_limit: int = 0,
        daily_limit: int = 0,
        now_fn=time.time,
    ) -> BudgetStatus:
        session_prompt, session_completion = self.get_session_usage()
        session_tokens = session_prompt + session_completion
        daily_prompt, daily_completion = self.get_daily_usage(now_fn=now_fn)
        daily_tokens = daily_prompt + daily_completion

        if session_limit > 0 and session_tokens >= session_limit:
            return BudgetStatus(
                session_tokens,
                session_limit,
                daily_tokens,
                daily_limit,
                False,
                "Session token budget reached.",
            )
        if daily_limit > 0 and daily_tokens >= daily_limit:
            return BudgetStatus(
                session_tokens,
                session_limit,
                daily_tokens,
                daily_limit,
                False,
                "Daily token budget reached.",
            )
        return BudgetStatus(
            session_tokens,
            session_limit,
            daily_tokens,
            daily_limit,
            True,
            "Token budgets allow provider calls.",
        )

    # --- Long-Term Fact Memory ---

    CONTEXTS = {"general", "personal", "professional"}

    @classmethod
    def _normalize_context(cls, context: Optional[str]) -> str:
        scope = (context or "general").strip().lower()
        if scope == "work":
            scope = "professional"
        return scope if scope in cls.CONTEXTS else "general"

    @property
    def current_context(self) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT setting_value FROM app_settings WHERE setting_key = 'active_context'"
            ).fetchone()
        value = row[0] if row else "general"
        return value if value in self.CONTEXTS else "general"

    def set_context(self, context: str) -> bool:
        raw = context.strip().lower()
        clean = self._normalize_context(raw)
        if raw not in self.CONTEXTS and raw != "work":
            return False
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO app_settings (setting_key, setting_value) VALUES ('active_context', ?)
                   ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value""",
                (clean,),
            )
        return True

    def set_app_setting(self, key: str, value: str) -> None:
        clean_key = key.strip().lower()
        if not clean_key:
            return
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO app_settings (setting_key, setting_value) VALUES (?, ?)
                   ON CONFLICT(setting_key) DO UPDATE SET setting_value = excluded.setting_value""",
                (clean_key, value.strip()),
            )

    def get_app_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT setting_value FROM app_settings WHERE setting_key = ?",
                (key.strip().lower(),),
            ).fetchone()
        return row[0] if row else default

    def delete_app_setting(self, key: str) -> None:
        clean_key = key.strip().lower()
        if not clean_key:
            return
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM app_settings WHERE setting_key = ?",
                (clean_key,),
            )

    @staticmethod
    def _extract_keywords(text: str) -> set[str]:
        stop = {
            "the", "is", "are", "a", "an", "and", "or", "to", "in", "of", "for",
            "on", "my", "i", "that", "this", "it", "am", "what", "who", "do", "you",
            "remember", "about", "me", "with", "use", "prefer",
        }
        tokens = set(re.findall(r"[a-z0-9]+", text.lower()))
        return {t for t in tokens if len(t) > 1 and t not in stop}

    def save_fact(self, fact_text: str, context: Optional[str] = None, source: str = "explicit_user") -> str:
        clean = " ".join(fact_text.strip().split())
        if not clean:
            return "Please specify something to remember."
        scope = self._normalize_context(context or self.current_context)
        kw = " ".join(sorted(self._extract_keywords(clean)))
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO facts (fact_text, keywords, updated_at, context, source) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(fact_text, context) DO UPDATE SET
                    keywords = excluded.keywords,
                    updated_at = excluded.updated_at,
                    source = excluded.source
                """,
                (clean, kw, time.time(), scope, source),
            )
        return f"Remembered: {clean}" if scope == "general" else f"Remembered ({scope}): {clean}"

    @staticmethod
    def _looks_personal(query: str) -> bool:
        return bool(re.search(r"\b(my|mine|i|i'm|i've|me|prefer|remember)\b", query.lower()))

    def recall_facts(self, query: str, limit: int = 3, context: Optional[str] = None) -> List[str]:
        q_kw = self._extract_keywords(query)
        scope = self._normalize_context(context or self.current_context)
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT fact_text, keywords FROM facts
                   WHERE context = 'general' OR context = ? ORDER BY updated_at DESC""",
                (scope,),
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
        if scored:
            return [item[1] for item in scored[:limit]]
        if self._looks_personal(query):
            return [r[0] for r in rows[: min(2, limit)]]
        return []

    def list_facts(self, context: Optional[str] = None) -> List[str]:
        scope = self._normalize_context(context or self.current_context)
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT fact_text FROM facts
                   WHERE context = 'general' OR context = ? ORDER BY updated_at DESC""",
                (scope,),
            ).fetchall()
        return [r[0] for r in rows]

    def list_memory_records(self, context: Optional[str] = None) -> List[MemoryFact]:
        scope = self._normalize_context(context or self.current_context)
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, fact_text, context, source, updated_at FROM facts
                   WHERE context = 'general' OR context = ?
                   ORDER BY updated_at DESC, id DESC""",
                (scope,),
            ).fetchall()
        return [MemoryFact(int(row[0]), row[1], row[2], row[3], float(row[4])) for row in rows]

    def search_facts(self, query: str, limit: int = 5) -> List[MemoryFact]:
        query_keywords = self._extract_keywords(query)
        records = self.list_memory_records()
        if not query_keywords:
            return records[:limit]
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, keywords FROM facts
                   WHERE context = 'general' OR context = ?""",
                (self.current_context,),
            ).fetchall()
        scores = {
            int(row[0]): len(query_keywords & set((row[1] or "").split()))
            for row in rows
        }
        matches = [record for record in records if scores.get(record.id, 0) > 0]
        matches.sort(key=lambda record: (-scores[record.id], -record.updated_at, -record.id))
        return matches[:limit]

    def update_fact(self, fact_id: int, fact_text: str) -> str:
        clean = " ".join(fact_text.strip().split())
        if not clean:
            return "Please specify the updated memory text."
        keywords = " ".join(sorted(self._extract_keywords(clean)))
        with self._connect() as conn:
            row = conn.execute("SELECT context FROM facts WHERE id = ?", (fact_id,)).fetchone()
            if not row:
                return f"Memory #{fact_id} not found."
            try:
                conn.execute(
                    "UPDATE facts SET fact_text = ?, keywords = ?, updated_at = ? WHERE id = ?",
                    (clean, keywords, time.time(), fact_id),
                )
            except sqlite3.IntegrityError:
                return "That exact memory already exists in this context."
        return f"Updated memory #{fact_id}."

    def delete_fact(self, fact_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM facts WHERE id = ? AND (context = 'general' OR context = ?)",
                (fact_id, self.current_context),
            )
            return cur.rowcount > 0

    def forget_fact(self, keyword: str, context: Optional[str] = None) -> int:
        scope = self._normalize_context(context or self.current_context)
        needle = f"%{keyword.strip().lower()}%"
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM facts WHERE LOWER(fact_text) LIKE ? AND (context = 'general' OR context = ?)",
                (needle, scope),
            )
            return int(cur.rowcount or 0)
