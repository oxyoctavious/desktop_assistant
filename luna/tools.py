"""Token-efficient, on-demand tools: SQLite tasks/notes, safe local files, and web lookup."""

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional
import urllib.parse
import urllib.request

from luna.auth import AuthManager
from luna.system_ops import SystemController


@dataclass(frozen=True)
class ToolResult:
    handled: bool
    text: str
    needs_synthesis: bool = False


def default_web_fetch(query: str, timeout: float = 4.0) -> str:
    """Fetch a compact JSON summary from DuckDuckGo Instant Answer API (no HTML bloat)."""
    encoded = urllib.parse.quote_plus(query.strip())
    url = f"https://api.duckduckgo.com/?q={encoded}&format=json&no_html=1&skip_disambig=1"
    req = urllib.request.Request(url, headers={"User-Agent": "LunaAssistant/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        return abstract[:500]
    answer = (data.get("Answer") or "").strip()
    if answer:
        return answer[:500]
    topics = data.get("RelatedTopics") or []
    for topic in topics:
        if isinstance(topic, dict) and topic.get("Text"):
            return str(topic["Text"])[:500]
    return "No quick web summary found."


class ToolRegistry:
    """Executes local tools directly (0 tokens) or via on-demand LLM schemas."""

    def __init__(
        self,
        db_path: Path,
        safe_files_dir: Path,
        auth: AuthManager,
        system: SystemController,
        web_fetcher: Callable[[str], str] = default_web_fetch,
        clipboard_reader: Optional[Callable[[], str]] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.safe_files_dir = Path(safe_files_dir).resolve()
        self.safe_files_dir.mkdir(parents=True, exist_ok=True)
        self.auth = auth
        self.system = system
        self._web_fetch = web_fetcher
        self._clipboard_reader = clipboard_reader or self._default_clipboard_reader
        self._init_db()

    @staticmethod
    def _default_clipboard_reader() -> str:
        import pyperclip

        return str(pyperclip.paste() or "")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS notes (
                    title TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );
                """
            )

    # --- Task & Note Operations ---

    def add_task(self, title: str) -> str:
        clean = title.strip()
        if not clean:
            return "Please specify a task description."
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO tasks (title, done, created_at) VALUES (?, 0, ?)",
                (clean, time.time()),
            )
            task_id = cur.lastrowid
        return f"Added task #{task_id}: {clean}"

    def list_tasks(self, include_done: bool = False) -> str:
        with self._connect() as conn:
            if include_done:
                rows = conn.execute("SELECT id, title, done FROM tasks ORDER BY id").fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, title, done FROM tasks WHERE done = 0 ORDER BY id"
                ).fetchall()
        if not rows:
            return "You have no pending tasks."
        lines = [f"#{row[0]} [{'x' if row[2] else ' '}] {row[1]}" for row in rows]
        return "Tasks:\n" + "\n".join(lines)

    def complete_task(self, task_id: int) -> str:
        with self._connect() as conn:
            cur = conn.execute("UPDATE tasks SET done = 1 WHERE id = ?", (task_id,))
        if cur.rowcount == 0:
            return f"Task #{task_id} not found."
        return f"Completed task #{task_id}."

    def save_note(self, title: str, content: str) -> str:
        clean_title = title.strip().lower()
        if not clean_title or not content.strip():
            return "Both note title and content are required."
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO notes (title, content, updated_at) VALUES (?, ?, ?)
                ON CONFLICT(title) DO UPDATE SET
                    content = excluded.content,
                    updated_at = excluded.updated_at
                """,
                (clean_title, content.strip(), time.time()),
            )
        return f"Saved note '{clean_title}'."

    def read_note(self, title: str) -> str:
        clean_title = title.strip().lower()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT content FROM notes WHERE title = ?", (clean_title,)
            ).fetchone()
        if not row:
            return f"No note found with title '{clean_title}'."
        return f"Note '{clean_title}': {row[0]}"

    def list_notes(self) -> str:
        with self._connect() as conn:
            rows = conn.execute("SELECT title FROM notes ORDER BY updated_at DESC").fetchall()
        if not rows:
            return "No saved notes yet."
        return "Saved notes: " + ", ".join(r[0] for r in rows)

    # --- Safe Local File Reading ---

    def read_safe_file(self, filename: str, max_chars: int = 600) -> str:
        candidate = (self.safe_files_dir / filename).resolve()
        try:
            candidate.relative_to(self.safe_files_dir)
        except ValueError:
            return "Access denied: path escapes the safe files directory."
        if not candidate.is_file():
            return f"File '{filename}' not found in safe folder."
        text = candidate.read_text(encoding="utf-8", errors="replace").strip()
        if len(text) > max_chars:
            return text[:max_chars] + "... [truncated]"
        return text or "(empty file)"

    def read_clipboard(self, max_chars: int = 1200) -> str:
        try:
            text = self._clipboard_reader().strip()
        except Exception as exc:
            return f"Clipboard unavailable: {exc}"
        if not text:
            return "Clipboard is empty."
        if len(text) > max_chars:
            return text[:max_chars] + "... [truncated]"
        return text

    # --- Zero-token Direct Matching ---

    def try_direct(self, query: str) -> ToolResult:
        text = query.strip()
        lower = text.lower()

        if lower in ("read clipboard", "show clipboard", "clipboard", "what is in my clipboard"):
            clip = self.read_clipboard(max_chars=500)
            return ToolResult(True, f"Clipboard: {clip}" if not clip.startswith("Clipboard") else clip)

        if lower in ("list tasks", "show tasks", "my tasks", "todos", "to-do list"):
            return ToolResult(True, self.list_tasks())

        m_add = re.match(r"^(?:add task|add todo|remind me to)\s+(.+)$", text, re.IGNORECASE)
        if m_add:
            return ToolResult(True, self.add_task(m_add.group(1)))

        m_done = re.match(r"^(?:complete|finish|done)\s+task\s+#?(\d+)$", lower)
        if m_done:
            return ToolResult(True, self.complete_task(int(m_done.group(1))))

        if lower in ("list notes", "show notes", "my notes"):
            return ToolResult(True, self.list_notes())

        m_save_note = re.match(r"^save note\s+([^:]+):\s*(.+)$", text, re.IGNORECASE)
        if m_save_note:
            return ToolResult(True, self.save_note(m_save_note.group(1), m_save_note.group(2)))

        m_read_note = re.match(r"^read note\s+(.+)$", text, re.IGNORECASE)
        if m_read_note:
            return ToolResult(True, self.read_note(m_read_note.group(1)))

        m_search = re.match(r"^(?:search web for|web search|look up)\s+(.+)$", text, re.IGNORECASE)
        if m_search:
            try:
                summary = self._web_fetch(m_search.group(1))
                return ToolResult(True, summary)
            except Exception as exc:
                return ToolResult(True, f"Web lookup failed: {exc}")

        return ToolResult(False, "")

    # --- On-Demand LLM Schemas (Token-Saving) ---

    def select_schemas(self, query: str) -> List[Dict[str, Any]]:
        """Attach only relevant tool schemas when the query hints at an action."""
        lower = query.lower()
        schemas: List[Dict[str, Any]] = []

        if any(w in lower for w in ("task", "todo", "to-do", "remind", "reminder")):
            schemas.extend(
                [
                    {
                        "type": "function",
                        "function": {
                            "name": "add_task",
                            "description": "Add a pending task or reminder.",
                            "parameters": {
                                "type": "object",
                                "properties": {"title": {"type": "string"}},
                                "required": ["title"],
                            },
                        },
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "list_tasks",
                            "description": "List pending tasks.",
                            "parameters": {"type": "object", "properties": {}},
                        },
                    },
                ]
            )

        if any(w in lower for w in ("note", "notes", "memo")):
            schemas.extend(
                [
                    {
                        "type": "function",
                        "function": {
                            "name": "save_note",
                            "description": "Save or update a note.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "title": {"type": "string"},
                                    "content": {"type": "string"},
                                },
                                "required": ["title", "content"],
                            },
                        },
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "read_note",
                            "description": "Read a saved note by title.",
                            "parameters": {
                                "type": "object",
                                "properties": {"title": {"type": "string"}},
                                "required": ["title"],
                            },
                        },
                    },
                ]
            )

        if any(w in lower for w in ("file", "document", "read ")):
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": "read_safe_file",
                        "description": "Read a text file from Luna's safe folder.",
                        "parameters": {
                            "type": "object",
                            "properties": {"filename": {"type": "string"}},
                            "required": ["filename"],
                        },
                    },
                }
            )

        if any(w in lower for w in ("search", "latest", "who is", "news", "lookup")):
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": "web_lookup",
                        "description": "Look up a concise factual summary online.",
                        "parameters": {
                            "type": "object",
                            "properties": {"query": {"type": "string"}},
                            "required": ["query"],
                        },
                    },
                }
            )

        return schemas

    def execute_tool_call(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        if name == "add_task":
            return ToolResult(True, self.add_task(str(arguments.get("title", ""))))
        if name == "list_tasks":
            return ToolResult(True, self.list_tasks())
        if name == "complete_task":
            return ToolResult(True, self.complete_task(int(arguments.get("task_id", 0))))
        if name == "save_note":
            return ToolResult(
                True,
                self.save_note(str(arguments.get("title", "")), str(arguments.get("content", ""))),
            )
        if name == "read_note":
            return ToolResult(True, self.read_note(str(arguments.get("title", ""))), needs_synthesis=True)
        if name == "read_safe_file":
            return ToolResult(
                True,
                self.read_safe_file(str(arguments.get("filename", ""))),
                needs_synthesis=True,
            )
        if name == "web_lookup":
            try:
                summary = self._web_fetch(str(arguments.get("query", "")))
                return ToolResult(True, summary, needs_synthesis=True)
            except Exception as exc:
                return ToolResult(True, f"Web lookup failed: {exc}")
        return ToolResult(False, f"Unknown tool '{name}'.")
