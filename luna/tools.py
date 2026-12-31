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
from luna.confirmations import ACTION_LABELS, ConfirmationError, ConfirmationGate
from luna.office import OfficeDocumentReader, OfficeDocumentWriter, parse_cell_pairs
from luna.permissions import PermissionPolicy
from luna.provenance import sources_for_tool
from luna.system_ops import SystemController


@dataclass(frozen=True)
class ToolResult:
    handled: bool
    text: str
    needs_synthesis: bool = False
    needs_confirmation: bool = False
    confirmation: Optional[dict] = None
    sources: tuple = ()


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
        confirmations: Optional[ConfirmationGate] = None,
    ) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.safe_files_dir = Path(safe_files_dir).resolve()
        self.safe_files_dir.mkdir(parents=True, exist_ok=True)
        self.auth = auth
        self.system = system
        self._web_fetch = web_fetcher
        self._clipboard_reader = clipboard_reader or self._default_clipboard_reader
        self.office_reader = OfficeDocumentReader(self.safe_files_dir)
        self.office_writer = OfficeDocumentWriter(self.safe_files_dir)
        self.permission_policy = PermissionPolicy()
        self.confirmations = confirmations or ConfirmationGate()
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
                CREATE TABLE IF NOT EXISTS tool_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    permission TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                """
            )

    def _record_tool_audit(self, action: str, permission: str, outcome: str) -> None:
        # Audit metadata only; never persist tool arguments, clipboard contents, or file text.
        try:
            with self._connect() as conn:
                conn.execute(
                    "INSERT INTO tool_audit (action, permission, outcome, created_at) VALUES (?, ?, ?, ?)",
                    (action, permission, outcome, time.time()),
                )
        except sqlite3.Error:
            # A broken audit write must not crash a read-only assistant response.
            pass

    def _run_permissioned(
        self,
        action: str,
        operation: Callable[[], str],
        *,
        needs_synthesis: bool = False,
        confirmed: bool = False,
        arguments: Optional[Dict[str, Any]] = None,
        summary: Optional[str] = None,
    ) -> ToolResult:
        decision = self.permission_policy.evaluate(action, confirmed=confirmed)
        if not decision.allowed and decision.requires_confirmation:
            public, replaced = self.confirmations.create(
                action=action,
                runner=operation,
                arguments=arguments,
                summary=summary,
            )
            if replaced is not None:
                self._record_tool_audit(replaced.action, "execute", "cancelled")
            self._record_tool_audit(action, decision.level.value, "pending")
            label = ACTION_LABELS.get(action, action.replace("_", " "))
            return ToolResult(
                True,
                f"{label} needs confirmation. Confirm or cancel in the HUD, or say confirm / cancel.",
                needs_confirmation=True,
                confirmation=public,
            )
        if not decision.allowed:
            self._record_tool_audit(action, decision.level.value, "denied")
            return ToolResult(True, f"Permission denied: {decision.reason}")
        try:
            text = operation()
        except Exception as extra:
            self._record_tool_audit(action, decision.level.value, "failed")
            return ToolResult(True, f"Tool '{action}' failed: {extra}")
        self._record_tool_audit(action, decision.level.value, "completed")
        return ToolResult(
            True,
            text,
            needs_synthesis=needs_synthesis,
            sources=sources_for_tool(action, arguments),
        )

    def confirm_pending(
        self,
        confirmation_id: str = "",
        session_id: Optional[str] = None,
    ) -> ToolResult:
        expired = self.confirmations.expire_stale()
        if expired is not None:
            self._record_tool_audit(expired.action, "execute", "expired")
            return ToolResult(True, "Confirmation expired. The action was not run.")
        try:
            pending = self.confirmations.confirm(confirmation_id, session_id)
        except ConfirmationError as extra:
            return ToolResult(True, str(extra))
        self._record_tool_audit(pending.action, "execute", "confirmed")
        try:
            text = pending.runner()
        except Exception as extra:
            self._record_tool_audit(pending.action, "execute", "failed")
            return ToolResult(True, f"Tool '{pending.action}' failed: {extra}")
        self._record_tool_audit(pending.action, "execute", "completed")
        return ToolResult(
            True,
            text,
            sources=sources_for_tool(pending.action, pending.arguments),
        )

    def cancel_pending(
        self,
        confirmation_id: str = "",
        session_id: Optional[str] = None,
    ) -> ToolResult:
        expired = self.confirmations.expire_stale()
        if expired is not None:
            self._record_tool_audit(expired.action, "execute", "expired")
            return ToolResult(True, "Confirmation expired. The action was not run.")
        try:
            pending = self.confirmations.cancel(confirmation_id, session_id)
        except ConfirmationError as extra:
            return ToolResult(True, str(extra))
        self._record_tool_audit(pending.action, "execute", "denied")
        label = ACTION_LABELS.get(pending.action, pending.action.replace("_", " "))
        return ToolResult(True, f"Cancelled: {label} was not run.")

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

    def read_office_document(self, filename: str) -> str:
        return self.office_reader.read(filename)

    def _office_write_result(
        self,
        *,
        filename: str,
        operation: str,
        text: str = "",
        cells: Optional[Dict[str, Any]] = None,
        find: str = "",
        replace: str = "",
        prepare_only: bool = False,
    ) -> ToolResult:
        arguments: Dict[str, Any] = {
            "filename": filename,
            "operation": operation,
            "text": text,
            "find": find,
            "replace": replace,
        }
        if cells:
            arguments["cells"] = cells
        try:
            plan = self.office_writer.prepare_from_arguments(arguments)
        except (ValueError, FileNotFoundError, OSError) as extra:
            return ToolResult(True, str(extra))
        action = "prepare_office_document" if prepare_only else "write_office_document"
        runner = (
            (lambda: self.office_writer.describe(plan))
            if prepare_only
            else (lambda: self.office_writer.execute(plan))
        )
        return self._run_permissioned(
            action,
            runner,
            arguments={"filename": plan.filename, "operation": plan.operation},
            summary=plan.summary,
        )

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
            return self._run_permissioned(
                "read_clipboard",
                lambda: (
                    lambda clip: f"Clipboard: {clip}" if not clip.startswith("Clipboard") else clip
                )(self.read_clipboard(max_chars=500)),
            )

        if lower in ("list tasks", "show tasks", "my tasks", "todos", "to-do list"):
            return self._run_permissioned("list_tasks", self.list_tasks)

        office = re.match(
            r"^(?:inspect|read) office file\s+(.+\.(?:xlsx|docx|xls|doc))$",
            text,
            re.IGNORECASE,
        )
        if office:
            filename = office.group(1).strip().strip('"')
            return self._run_permissioned(
                "read_office_document",
                lambda: self.read_office_document(filename),
                needs_synthesis=False,
                arguments={"filename": filename},
            )

        office_name = r"(\S+\.(?:xlsx|docx|xls|doc))"
        prepare_office = re.match(
            rf"^(?:prepare office (?:file|document)|prepare (?:spreadsheet|workbook|word (?:file|document)))\s+{office_name}(?:\s+(?:with\s+)?(.+))?$",
            text,
            re.IGNORECASE,
        )
        if prepare_office:
            filename = prepare_office.group(1).strip().strip('"')
            rest = (prepare_office.group(2) or "").strip()
            suffix = Path(filename).suffix.lower()
            target = (self.safe_files_dir / filename).resolve()
            exists = False
            try:
                target.relative_to(self.safe_files_dir)
                exists = target.is_file()
            except ValueError:
                exists = False
            if suffix == ".xlsx":
                operation = "edit" if exists else "create"
            else:
                operation = "append" if exists else "create"
            return self._office_write_result(
                filename=filename,
                operation=operation,
                text=rest,
                cells=parse_cell_pairs(rest) or None,
                prepare_only=True,
            )

        create_office = re.match(
            rf"^(?:create|write) (?:office (?:file|document)|(?:spreadsheet|workbook|word (?:file|document)))\s+{office_name}(?:\s+(?:with\s+)?(.+))?$",
            text,
            re.IGNORECASE,
        )
        if create_office:
            filename = create_office.group(1).strip().strip('"')
            rest = (create_office.group(2) or "").strip()
            return self._office_write_result(
                filename=filename,
                operation="create",
                text=rest,
                cells=parse_cell_pairs(rest) or None,
            )

        append_office = re.match(
            rf"^append office (?:file|document)\s+{office_name}\s+(.+)$",
            text,
            re.IGNORECASE,
        )
        if append_office:
            return self._office_write_result(
                filename=append_office.group(1).strip().strip('"'),
                operation="append",
                text=append_office.group(2).strip(),
            )

        edit_office = re.match(
            rf"^(?:edit office (?:file|document)|set office cells?)\s+{office_name}\s+(.+)$",
            text,
            re.IGNORECASE,
        )
        if edit_office:
            rest = edit_office.group(2).strip()
            return self._office_write_result(
                filename=edit_office.group(1).strip().strip('"'),
                operation="edit",
                text=rest,
                cells=parse_cell_pairs(rest) or None,
            )

        replace_office = re.match(
            rf"^replace in office (?:file|document)\s+{office_name}\s+(.+?)\s+with\s+(.+)$",
            text,
            re.IGNORECASE,
        )
        if replace_office:
            return self._office_write_result(
                filename=replace_office.group(1).strip().strip('"'),
                operation="replace",
                find=replace_office.group(2).strip().strip('"'),
                replace=replace_office.group(3).strip().strip('"'),
            )

        m_add = re.match(r"^(?:add task|add todo|remind me to)\s+(.+)$", text, re.IGNORECASE)
        if m_add:
            title = m_add.group(1)
            return self._run_permissioned("add_task", lambda: self.add_task(title))

        m_done = re.match(r"^(?:complete|finish|done)\s+task\s+#?(\d+)$", lower)
        if m_done:
            task_id = int(m_done.group(1))
            return self._run_permissioned("complete_task", lambda: self.complete_task(task_id))

        if lower in ("list notes", "show notes", "my notes"):
            return self._run_permissioned("list_notes", self.list_notes)

        m_save_note = re.match(r"^save note\s+([^:]+):\s*(.+)$", text, re.IGNORECASE)
        if m_save_note:
            title, content = m_save_note.group(1), m_save_note.group(2)
            return self._run_permissioned("save_note", lambda: self.save_note(title, content))

        m_read_note = re.match(r"^read note\s+(.+)$", text, re.IGNORECASE)
        if m_read_note:
            title = m_read_note.group(1)
            return self._run_permissioned(
                "read_note",
                lambda: self.read_note(title),
                arguments={"title": title},
            )

        m_search = re.match(r"^(?:search web for|web search|look up)\s+(.+)$", text, re.IGNORECASE)
        if m_search:
            query = m_search.group(1)
            return self._run_permissioned(
                "web_lookup",
                lambda: self._web_fetch(query),
                arguments={"query": query},
            )

        return ToolResult(False, "")

    # --- On-Demand LLM Schemas (Token-Saving) ---

    def select_schemas(self, query: str) -> List[Dict[str, Any]]:
        """Attach only relevant tool schemas when the query hints at an action."""
        lower = query.lower()
        schemas: List[Dict[str, Any]] = []

        if any(
            w in lower
            for w in (
                "task",
                "todo",
                "to-do",
                "to do",
                "remind",
                "reminder",
                "on my list",
                "what's next",
                "whats next",
            )
        ):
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
                    {
                        "type": "function",
                        "function": {
                            "name": "complete_task",
                            "description": "Mark a pending task as done by numeric id.",
                            "parameters": {
                                "type": "object",
                                "properties": {"task_id": {"type": "integer"}},
                                "required": ["task_id"],
                            },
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

        office_terms = (
            ".xlsx",
            ".docx",
            ".xls",
            ".doc",
            "spreadsheet",
            "workbook",
            "word document",
            "office file",
            "office document",
        )
        office_actions = ("inspect", "read", "summarize", "analyze", "extract")
        office_write_actions = ("create", "write", "edit", "append", "replace", "prepare")
        mentions_office = any(term in lower for term in office_terms)

        def _office_action_mentioned(actions: tuple[str, ...]) -> bool:
            return any(re.search(rf"\b{re.escape(action)}\b", lower) for action in actions)

        is_office_write = mentions_office and _office_action_mentioned(office_write_actions)
        is_office_request = mentions_office and _office_action_mentioned(office_actions)

        if any(w in lower for w in ("file", "document", "read ")) and not is_office_request:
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

        if is_office_request:
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": "read_office_document",
                        "description": "Read a .xlsx or .docx from LUNA's safe files folder. This tool never edits the file.",
                        "parameters": {
                            "type": "object",
                            "properties": {"filename": {"type": "string"}},
                            "required": ["filename"],
                        },
                    },
                }
            )

        if is_office_write:
            schemas.extend(
                [
                    {
                        "type": "function",
                        "function": {
                            "name": "prepare_office_document",
                            "description": "Validate a bounded .xlsx/.docx create or edit in the safe files folder without writing.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "filename": {"type": "string"},
                                    "operation": {
                                        "type": "string",
                                        "enum": ["create", "edit", "append", "replace"],
                                    },
                                    "text": {"type": "string"},
                                    "cells": {"type": "object"},
                                    "find": {"type": "string"},
                                    "replace": {"type": "string"},
                                },
                                "required": ["filename", "operation"],
                            },
                        },
                    },
                    {
                        "type": "function",
                        "function": {
                            "name": "write_office_document",
                            "description": "Create or edit a .xlsx/.docx in the safe files folder after user confirmation. Never uses Office COM. Legacy .xls/.doc is not approved.",
                            "parameters": {
                                "type": "object",
                                "properties": {
                                    "filename": {"type": "string"},
                                    "operation": {
                                        "type": "string",
                                        "enum": ["create", "edit", "append", "replace"],
                                    },
                                    "text": {"type": "string"},
                                    "cells": {"type": "object"},
                                    "find": {"type": "string"},
                                    "replace": {"type": "string"},
                                },
                                "required": ["filename", "operation"],
                            },
                        },
                    },
                ]
            )

        if any(
            w in lower
            for w in ("search", "latest", "who is", "news", "lookup", "look up", "define ")
        ):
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

        app_names = ("notepad", "calculator", "vs code", "vscode", "file explorer")
        if any(w in lower for w in ("open", "launch", "start")) and any(
            app in lower for app in app_names
        ):
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": "open_application",
                        "description": "Open one application from LUNA's fixed local allowlist.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "application": {
                                    "type": "string",
                                    "enum": ["notepad", "calculator", "vs code", "file explorer"],
                                }
                            },
                            "required": ["application"],
                        },
                    },
                }
            )

        return schemas

    def execute_tool_call(self, name: str, arguments: Dict[str, Any]) -> ToolResult:
        if name in {"prepare_office_document", "write_office_document"}:
            return self._office_write_result(
                filename=str(arguments.get("filename") or ""),
                operation=str(arguments.get("operation") or "create"),
                text=str(arguments.get("text") or ""),
                cells=arguments.get("cells") if isinstance(arguments.get("cells"), dict) else None,
                find=str(arguments.get("find") or ""),
                replace=str(arguments.get("replace") or ""),
                prepare_only=name == "prepare_office_document",
            )
        actions: Dict[str, tuple[Callable[[], str], bool]] = {
            "add_task": (lambda: self.add_task(str(arguments.get("title", ""))), False),
            "list_tasks": (self.list_tasks, False),
            "complete_task": (
                lambda: self.complete_task(int(arguments.get("task_id", 0))), False
            ),
            "save_note": (
                lambda: self.save_note(
                    str(arguments.get("title", "")), str(arguments.get("content", ""))
                ),
                False,
            ),
            "read_note": (
                lambda: self.read_note(str(arguments.get("title", ""))), True
            ),
            "read_safe_file": (
                lambda: self.read_safe_file(str(arguments.get("filename", ""))), True
            ),
            "read_office_document": (
                lambda: self.read_office_document(str(arguments.get("filename", ""))), True
            ),
            "web_lookup": (
                lambda: self._web_fetch(str(arguments.get("query", ""))), True
            ),
            "open_application": (
                lambda: self.system.open_application(
                    str(arguments.get("application", ""))
                ).message,
                False,
            ),
        }
        action = actions.get(name)
        if action is None:
            return self._run_permissioned(name, lambda: "", arguments=arguments)
        operation, needs_synthesis = action
        summary = None
        if name == "open_application":
            app = str(arguments.get("application") or "").strip() or "application"
            summary = f"Open {app} from the allowlist."
        return self._run_permissioned(
            name,
            operation,
            needs_synthesis=needs_synthesis,
            arguments=arguments,
            summary=summary,
        )
