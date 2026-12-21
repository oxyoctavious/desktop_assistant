from zipfile import ZipFile

from luna.auth import AuthManager
from luna.office import OfficeDocumentReader
from luna.system_ops import SystemController
from luna.tools import ToolRegistry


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
