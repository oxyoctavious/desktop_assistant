from zipfile import ZipFile

from luna.auth import AuthManager
from luna.config import LunaConfig
from luna.memory import MemoryStore
from luna.office import LEGACY_MESSAGE, OfficeDocumentReader
from luna.system_ops import SystemController
from luna.tools import ToolRegistry
from main import LunaAssistant


def _write_minimal_xlsx(path):
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sales" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="worksheet"/>'
            "</Relationships>",
        )
        archive.writestr(
            "xl/sharedStrings.xml",
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>Month</t></si><si><t>Revenue</t></si><si><t>January</t></si>"
            "</sst>",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="s"><v>1</v></c></row><row r="2">'
            '<c r="A2" t="s"><v>2</v></c><c r="B2"><v>1250</v></c>'
            "</row></sheetData></worksheet>",
        )


def _write_minimal_docx(path):
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Quarterly report</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Revenue grew by 12 percent.</w:t></w:r></w:p></w:body></document>",
        )


def test_office_reader_extracts_word_and_excel_read_only(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    _write_minimal_xlsx(safe_dir / "sales.xlsx")
    _write_minimal_docx(safe_dir / "report.docx")
    reader = OfficeDocumentReader(safe_dir)

    sheet = reader.read("sales.xlsx")
    document = reader.read("report.docx")

    assert "Worksheets: Sales" in sheet
    assert "A1=Month" in sheet and "B2=1250" in sheet
    assert "Quarterly report" in document and "Revenue grew by 12 percent." in document
    assert sorted(path.name for path in safe_dir.iterdir()) == ["report.docx", "sales.xlsx"]


def test_office_reader_restricts_paths_and_formats(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    (safe_dir / "notes.txt").write_text("plain text", encoding="utf-8")
    (tmp_path / "secret.xlsx").write_bytes(b"not a workbook")
    reader = OfficeDocumentReader(safe_dir)

    try:
        reader.read("../secret.xlsx")
    except ValueError as exc:
        assert "Access denied" in str(exc)
    else:
        raise AssertionError("path traversal should be blocked")

    try:
        reader.read("notes.txt")
    except ValueError as exc:
        assert "Supported Office formats" in str(exc)
    else:
        raise AssertionError("unsupported file types should be rejected")


def test_office_file_tool_is_read_permission_and_safe_folder_only(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    _write_minimal_docx(safe_dir / "report.docx")
    auth = AuthManager(pin=None)
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=safe_dir,
        auth=auth,
        system=SystemController(auth),
    )

    result = tools.execute_tool_call("read_office_document", {"filename": "report.docx"})

    assert result.handled
    assert result.needs_synthesis
    assert "Quarterly report" in result.text
    schema_names = [
        schema["function"]["name"]
        for schema in tools.select_schemas("read and analyze report.docx")
    ]
    assert schema_names == ["read_office_document"]


def _assistant(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    cfg = LunaConfig(db_path=tmp_path / "luna.db", safe_files_dir=safe_dir)
    assistant = LunaAssistant(config=cfg, memory=MemoryStore(cfg.db_path))
    return assistant, safe_dir


def test_prepare_office_write_does_not_create_file(tmp_path):
    assistant, safe_dir = _assistant(tmp_path)
    prepared = assistant.handle_input("prepare spreadsheet sales.xlsx with A1=Month B1=Revenue")
    assert prepared.tokens_used == 0
    assert "PREPARE" in prepared.text
    assert "no file written" in prepared.text.lower()
    assert prepared.confirmation is None
    assert not (safe_dir / "sales.xlsx").exists()


def test_create_xlsx_requires_confirmation_then_writes(tmp_path):
    assistant, safe_dir = _assistant(tmp_path)
    pending = assistant.handle_input("create spreadsheet sales.xlsx with A1=Month B1=Revenue")
    assert pending.confirmation
    assert pending.confirmation["action"] == "write_office_document"
    assert not (safe_dir / "sales.xlsx").exists()

    cancelled = assistant.handle_input("cancel")
    assert "Cancelled" in cancelled.text
    assert not (safe_dir / "sales.xlsx").exists()

    pending = assistant.handle_input("create spreadsheet sales.xlsx with A1=Month B1=Revenue")
    done = assistant.handle_input("confirm")
    assert "Wrote sales.xlsx" in done.text
    assert (safe_dir / "sales.xlsx").exists()
    preview = assistant.handle_input("read office file sales.xlsx")
    assert preview.confirmation is None
    assert "A1=Month" in preview.text
    assert "B1=Revenue" in preview.text


def test_edit_xlsx_backs_up_original(tmp_path):
    assistant, safe_dir = _assistant(tmp_path)
    assistant.handle_input("create spreadsheet sales.xlsx with A1=Month")
    assistant.handle_input("confirm")
    pending = assistant.handle_input("edit office file sales.xlsx A1=Updated B2=42")
    assert pending.confirmation
    done = assistant.handle_input("confirm")
    assert "Backup:" in done.text
    backups = list((safe_dir / ".orion-office-backups").glob("sales-*.xlsx"))
    assert len(backups) == 1
    preview = assistant.handle_input("read office file sales.xlsx")
    assert "A1=Updated" in preview.text
    assert "B2=42" in preview.text


def test_create_and_append_docx(tmp_path):
    assistant, safe_dir = _assistant(tmp_path)
    pending = assistant.handle_input("create word file report.docx Quarterly report")
    assert pending.confirmation
    assistant.handle_input("confirm")
    assistant.handle_input("append office file report.docx Revenue grew.")
    assistant.handle_input("confirm")
    preview = assistant.handle_input("read office file report.docx")
    assert "Quarterly report" in preview.text
    assert "Revenue grew." in preview.text


def test_office_write_rejects_legacy_path_escape_and_damage(tmp_path):
    assistant, safe_dir = _assistant(tmp_path)
    legacy = assistant.handle_input("create office file old.xls with A1=No")
    assert LEGACY_MESSAGE in legacy.text
    assert legacy.confirmation is None
    assert not (safe_dir / "old.xls").exists()

    secret = tmp_path / "secret.xlsx"
    secret.write_bytes(b"not-inside")
    escaped = assistant.handle_input("create spreadsheet ../secret.xlsx with A1=No")
    assert "Access denied" in escaped.text
    assert secret.read_bytes() == b"not-inside"

    damaged = safe_dir / "broken.xlsx"
    damaged.write_bytes(b"not a zip")
    bad = assistant.handle_input("edit office file broken.xlsx A1=Hi")
    assert "damaged" in bad.text.lower()
    assert bad.confirmation is None
    assert damaged.read_bytes() == b"not a zip"


def test_office_write_tool_schema_and_execute_confirmation(tmp_path):
    safe_dir = tmp_path / "safe"
    safe_dir.mkdir()
    auth = AuthManager(pin=None)
    tools = ToolRegistry(
        db_path=tmp_path / "luna.db",
        safe_files_dir=safe_dir,
        auth=auth,
        system=SystemController(auth),
    )
    names = [
        schema["function"]["name"]
        for schema in tools.select_schemas("create spreadsheet budget.xlsx")
    ]
    assert "write_office_document" in names
    assert "prepare_office_document" in names
    assert "read_office_document" not in names

    pending = tools.execute_tool_call(
        "write_office_document",
        {"filename": "budget.xlsx", "operation": "create", "cells": {"A1": "Item"}},
    )
    assert pending.needs_confirmation
    assert not (safe_dir / "budget.xlsx").exists()
    done = tools.confirm_pending(pending.confirmation["id"])
    assert "Wrote budget.xlsx" in done.text
    assert "Item" in tools.read_office_document("budget.xlsx")
