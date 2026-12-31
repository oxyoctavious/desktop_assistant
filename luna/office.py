"""Bounded Office Open XML read/write in a safe folder. No COM, no shell, no legacy OLE."""

from __future__ import annotations

from dataclasses import dataclass
import io
import posixpath
import re
import shutil
import time
from pathlib import Path
from typing import Any, Mapping, Optional
from xml.sax.saxutils import escape
import zipfile
import xml.etree.ElementTree as ET


MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_PREVIEW_ROWS = 12
MAX_PREVIEW_CELLS = 180
MAX_TEXT_CHARS = 12_000
MAX_WRITE_CELLS = 50
MAX_WRITE_PARAGRAPHS = 20
MAX_CELL_CHARS = 240
MAX_PARAGRAPH_CHARS = 800
BACKUP_DIR_NAME = ".orion-office-backups"
WRITE_SUFFIXES = {".xlsx", ".docx"}
LEGACY_SUFFIXES = {".xls", ".doc"}
LEGACY_MESSAGE = (
    "Legacy .xls/.doc is not approved. Convert the file to .xlsx or .docx."
)
_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
CELL_START = re.compile(r"([A-Za-z]{1,3}\d{1,7})\s*=")
CELL_REF = re.compile(r"^[A-Z]{1,3}\d{1,7}$")

NS = {
    "main": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "rel": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "package_rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "word": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
}


class OfficeDocumentReader:
    """Extract text or a small worksheet preview; never writes to documents."""

    def __init__(self, safe_dir: Path) -> None:
        self.safe_dir = Path(safe_dir).resolve()

    def _resolve(self, filename: str) -> Path:
        candidate = (self.safe_dir / filename).resolve()
        try:
            candidate.relative_to(self.safe_dir)
        except ValueError as exc:
            raise ValueError("Access denied: path escapes the safe files directory.") from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"File '{filename}' was not found in LUNA's safe files folder.")
        if candidate.stat().st_size > MAX_ARCHIVE_BYTES:
            raise ValueError("Office file is larger than LUNA's 25 MB read limit.")
        return candidate

    @staticmethod
    def _open_archive(path: Path) -> zipfile.ZipFile:
        archive = zipfile.ZipFile(path)
        total_size = sum(info.file_size for info in archive.infolist())
        if total_size > MAX_ARCHIVE_BYTES or len(archive.infolist()) > 5000:
            archive.close()
            raise ValueError("Office archive exceeds LUNA's safe extraction limits.")
        return archive

    def read(self, filename: str) -> str:
        path = self._resolve(filename)
        suffix = path.suffix.lower()
        if suffix in LEGACY_SUFFIXES:
            raise ValueError(LEGACY_MESSAGE)
        if suffix not in WRITE_SUFFIXES:
            raise ValueError("Supported Office formats are .xlsx and .docx.")
        try:
            with self._open_archive(path) as archive:
                if suffix == ".xlsx":
                    return self._read_workbook(archive, path.name)
                return self._read_word_document(archive, path.name)
        except zipfile.BadZipFile as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc
        except ET.ParseError as exc:
            raise ValueError("The Office document contains invalid XML.") from exc

    @staticmethod
    def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
        try:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
        except KeyError:
            return []
        return ["".join(node.itertext()) for node in root.findall("main:si", NS)]

    @staticmethod
    def _sheet_parts(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        relationships = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        targets = {
            rel.attrib["Id"]: rel.attrib["Target"]
            for rel in relationships.findall("package_rel:Relationship", NS)
            if rel.attrib.get("Id") and rel.attrib.get("Target")
        }
        parts = []
        for sheet in workbook.findall(".//main:sheet", NS):
            relation_id = sheet.attrib.get(f"{{{NS['rel']}}}id")
            target = targets.get(relation_id or "")
            if not target or target.startswith("/"):
                normalized = target.lstrip("/") if target else ""
            else:
                normalized = posixpath.normpath(posixpath.join("xl", target))
            if not normalized.startswith("xl/worksheets/") or ".." in normalized.split("/"):
                raise ValueError("Workbook contains an unsupported worksheet relationship.")
            parts.append((sheet.attrib.get("name", "Sheet"), normalized))
        return parts

    @staticmethod
    def _column_number(reference: str) -> int:
        letters = re.match(r"[A-Z]+", reference.upper())
        if not letters:
            return 0
        number = 0
        for character in letters.group(0):
            number = number * 26 + ord(character) - ord("A") + 1
        return number

    def _read_workbook(self, archive: zipfile.ZipFile, filename: str) -> str:
        shared = self._shared_strings(archive)
        sheets = self._sheet_parts(archive)
        if not sheets:
            return f"Workbook {filename} has no visible worksheets."

        output = [f"Excel workbook: {filename}", f"Worksheets: {', '.join(name for name, _ in sheets)}"]
        cells_left = MAX_PREVIEW_CELLS
        for sheet_name, part in sheets:
            root = ET.fromstring(archive.read(part))
            output.append(f"\n[{sheet_name}] Preview (up to {MAX_PREVIEW_ROWS} rows):")
            row_count = 0
            for row in root.findall(".//main:sheetData/main:row", NS):
                if row_count >= MAX_PREVIEW_ROWS or cells_left <= 0:
                    break
                values = []
                for cell in row.findall("main:c", NS):
                    if cells_left <= 0:
                        break
                    reference = cell.attrib.get("r", "")
                    value_node = cell.find("main:v", NS)
                    value = value_node.text if value_node is not None else ""
                    cell_type = cell.attrib.get("t")
                    if cell_type == "s" and value:
                        try:
                            value = shared[int(value)]
                        except (ValueError, IndexError):
                            value = "[invalid shared string]"
                    elif cell_type == "inlineStr":
                        inline = cell.find("main:is", NS)
                        value = "".join(inline.itertext()) if inline is not None else ""
                    if value:
                        values.append(f"{reference}={value[:240]}")
                        cells_left -= 1
                if values:
                    output.append("  " + " | ".join(values))
                row_count += 1
        return "\n".join(output)

    @staticmethod
    def _read_word_document(archive: zipfile.ZipFile, filename: str) -> str:
        root = ET.fromstring(archive.read("word/document.xml"))
        paragraphs = []
        for paragraph in root.findall(".//word:p", NS):
            text = "".join(node.text or "" for node in paragraph.findall(".//word:t", NS))
            if text.strip():
                paragraphs.append(text.strip())
        content = "\n".join(paragraphs)[:MAX_TEXT_CHARS]
        return f"Word document: {filename}\n{content or '(No readable text found.)'}"


def _clean_xml_text(value: Any, limit: int) -> str:
    text = _ILLEGAL_XML.sub("", str(value or "")).replace("\r\n", "\n").strip()
    return text[:limit]


def parse_cell_pairs(text: str) -> dict[str, str]:
    raw = (text or "").strip()
    if not raw:
        return {}
    matches = list(CELL_START.finditer(raw))
    if not matches:
        return {}
    cells: dict[str, str] = {}
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(raw)
        ref = match.group(1).upper()
        if not CELL_REF.match(ref):
            continue
        value = _clean_xml_text(raw[start:end], MAX_CELL_CHARS)
        if ref and value:
            cells[ref] = value
        if len(cells) >= MAX_WRITE_CELLS:
            break
    return cells


def parse_paragraphs(text: str) -> list[str]:
    raw = _clean_xml_text(text, MAX_PARAGRAPH_CHARS * MAX_WRITE_PARAGRAPHS)
    if not raw:
        return []
    parts = [part.strip() for part in re.split(r"\n+", raw) if part.strip()]
    return [_clean_xml_text(part, MAX_PARAGRAPH_CHARS) for part in parts[:MAX_WRITE_PARAGRAPHS]]


def _row_number(reference: str) -> int:
    digits = re.search(r"\d+", reference)
    return int(digits.group(0)) if digits else 1


def _is_number(value: str) -> bool:
    return bool(re.fullmatch(r"-?\d+(?:\.\d+)?", value.strip()))


def _zip_bytes(parts: Mapping[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


@dataclass(frozen=True)
class OfficeWritePlan:
    filename: str
    path: str
    operation: str
    cells: tuple[tuple[str, str], ...]
    paragraphs: tuple[str, ...]
    find: str
    replace: str
    exists: bool

    @property
    def summary(self) -> str:
        name = self.filename
        if self.operation == "create":
            extra = (
                f"{len(self.cells)} cells"
                if name.lower().endswith(".xlsx")
                else f"{len(self.paragraphs)} paragraph(s)"
            )
            return f"Create {name} in the safe files folder ({extra})."
        if self.operation == "edit":
            return f"Edit cells in {name} ({len(self.cells)} change(s)). Original is backed up."
        if self.operation == "append":
            return f"Append {len(self.paragraphs)} paragraph(s) to {name}. Original is backed up."
        if self.operation == "replace":
            return f"Replace text in {name}. Original is backed up."
        return f"Write Office file {name}."


class OfficeDocumentWriter:
    """Create or edit .xlsx/.docx under safe_dir. Never touches COM or files outside the folder."""

    def __init__(self, safe_dir: Path) -> None:
        self.safe_dir = Path(safe_dir).resolve()
        self.safe_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir = self.safe_dir / BACKUP_DIR_NAME

    def _resolve_target(self, filename: str) -> Path:
        raw = str(filename or "").strip().strip('"')
        if not raw or raw in {".", ".."}:
            raise ValueError("Office filename is required.")
        candidate = (self.safe_dir / raw).resolve()
        try:
            candidate.relative_to(self.safe_dir)
        except ValueError as exc:
            raise ValueError("Access denied: path escapes the safe files directory.") from exc
        if candidate == self.safe_dir:
            raise ValueError("Access denied: path escapes the safe files directory.")
        suffix = candidate.suffix.lower()
        if suffix in LEGACY_SUFFIXES:
            raise ValueError(LEGACY_MESSAGE)
        if suffix not in WRITE_SUFFIXES:
            raise ValueError("Supported Office write formats are .xlsx and .docx.")
        try:
            candidate.relative_to(self.backup_dir.resolve())
        except ValueError:
            pass
        else:
            raise ValueError("Office backups cannot be overwritten from commands.")
        return candidate

    def prepare(
        self,
        filename: str,
        operation: str,
        *,
        cells: Optional[Mapping[str, Any]] = None,
        text: str = "",
        find: str = "",
        replace: str = "",
    ) -> OfficeWritePlan:
        path = self._resolve_target(filename)
        op = (operation or "").strip().lower()
        if op not in {"create", "edit", "append", "replace"}:
            raise ValueError("Office write operation must be create, edit, append, or replace.")
        suffix = path.suffix.lower()
        exists = path.is_file()
        cell_pairs = tuple(
            (str(key).upper(), _clean_xml_text(value, MAX_CELL_CHARS))
            for key, value in (cells or {}).items()
            if CELL_REF.match(str(key).upper()) and _clean_xml_text(value, MAX_CELL_CHARS)
        )[:MAX_WRITE_CELLS]
        paragraphs = tuple(parse_paragraphs(text))
        find_text = _clean_xml_text(find, MAX_PARAGRAPH_CHARS)
        replace_text = _clean_xml_text(replace, MAX_PARAGRAPH_CHARS)

        if op == "create":
            if exists:
                raise ValueError(f"File '{path.name}' already exists. Use edit or append instead.")
            if suffix == ".xlsx" and not cell_pairs:
                fallback = parse_cell_pairs(text) or {"A1": _clean_xml_text(text, MAX_CELL_CHARS) or "Sheet1"}
                cell_pairs = tuple(fallback.items())[:MAX_WRITE_CELLS]
            if suffix == ".docx" and not paragraphs:
                paragraphs = (_clean_xml_text(text, MAX_PARAGRAPH_CHARS) or path.stem,)
        elif op == "edit":
            if suffix != ".xlsx":
                raise ValueError("Cell edits require a .xlsx workbook.")
            if not exists:
                raise FileNotFoundError(f"File '{path.name}' was not found in LUNA's safe files folder.")
            if not cell_pairs:
                cell_pairs = tuple(parse_cell_pairs(text).items())
            if not cell_pairs:
                raise ValueError("Provide at least one cell such as A1=value.")
            self._assert_readable(path)
        elif op == "append":
            if suffix != ".docx":
                raise ValueError("Append requires a .docx document.")
            if not exists:
                raise FileNotFoundError(f"File '{path.name}' was not found in LUNA's safe files folder.")
            if not paragraphs:
                raise ValueError("Provide text to append.")
            self._assert_readable(path)
        else:
            if suffix != ".docx":
                raise ValueError("Replace requires a .docx document.")
            if not exists:
                raise FileNotFoundError(f"File '{path.name}' was not found in LUNA's safe files folder.")
            if not find_text:
                raise ValueError("Provide the text to find and replace.")
            self._assert_readable(path)

        return OfficeWritePlan(
            filename=path.name,
            path=str(path),
            operation=op,
            cells=cell_pairs,
            paragraphs=paragraphs,
            find=find_text,
            replace=replace_text,
            exists=exists,
        )

    def prepare_from_arguments(self, arguments: Optional[Mapping[str, Any]]) -> OfficeWritePlan:
        args = dict(arguments or {})
        raw_cells = args.get("cells")
        cells: dict[str, Any] = {}
        if isinstance(raw_cells, Mapping):
            cells = dict(raw_cells)
        elif isinstance(raw_cells, str):
            cells = parse_cell_pairs(raw_cells)
        return self.prepare(
            str(args.get("filename") or ""),
            str(args.get("operation") or "create"),
            cells=cells,
            text=str(args.get("text") or ""),
            find=str(args.get("find") or ""),
            replace=str(args.get("replace") or ""),
        )

    def describe(self, plan: OfficeWritePlan) -> str:
        lines = [f"PREPARE {plan.operation} {plan.filename} (no file written)."]
        if plan.cells:
            preview = ", ".join(f"{key}={value}" for key, value in plan.cells[:8])
            lines.append(f"Cells: {preview}")
        if plan.paragraphs:
            lines.append("Text: " + " / ".join(plan.paragraphs[:4]))
        if plan.find:
            lines.append(f"Find: {plan.find} -> {plan.replace}")
        lines.append("Confirm a write command to execute. Files stay in the safe folder.")
        return "\n".join(lines)

    def execute(self, plan: OfficeWritePlan) -> str:
        path = Path(plan.path).resolve()
        try:
            path.relative_to(self.safe_dir)
        except ValueError as exc:
            raise ValueError("Access denied: path escapes the safe files directory.") from exc
        if path.suffix.lower() in LEGACY_SUFFIXES:
            raise ValueError(LEGACY_MESSAGE)
        backup: Optional[Path] = None
        if plan.operation == "create":
            if path.exists():
                raise ValueError(f"File '{path.name}' already exists. The write was not run.")
            data = self._build_new(plan)
        else:
            if not path.is_file():
                raise FileNotFoundError(f"File '{path.name}' was not found in LUNA's safe files folder.")
            self._assert_readable(path)
            if plan.operation == "edit":
                data = self._edit_xlsx_cells(path, dict(plan.cells))
            elif plan.operation == "append":
                data = self._append_docx(path, list(plan.paragraphs))
            else:
                data = self._replace_docx(path, plan.find, plan.replace)
            backup = self._backup(path)
        self._atomic_write(path, data)
        extra = f" Backup: {backup.name}." if backup is not None else ""
        return f"Wrote {path.name} in the safe files folder.{extra}"

    def _assert_readable(self, path: Path) -> None:
        if path.stat().st_size > MAX_ARCHIVE_BYTES:
            raise ValueError("Office file is larger than LUNA's 25 MB write limit.")
        try:
            with zipfile.ZipFile(path) as archive:
                if sum(info.file_size for info in archive.infolist()) > MAX_ARCHIVE_BYTES:
                    raise ValueError("Office archive exceeds LUNA's safe extraction limits.")
        except zipfile.BadZipFile as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc

    def _backup(self, path: Path) -> Path:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = self.backup_dir / f"{path.stem}-{stamp}{path.suffix}"
        index = 1
        while dest.exists():
            dest = self.backup_dir / f"{path.stem}-{stamp}-{index}{path.suffix}"
            index += 1
        shutil.copy2(path, dest)
        return dest

    def _atomic_write(self, path: Path, data: bytes) -> None:
        if len(data) > MAX_ARCHIVE_BYTES:
            raise ValueError("Office write exceeds LUNA's 25 MB size limit.")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".orion-tmp")
        try:
            tmp.write_bytes(data)
            tmp.replace(path)
        finally:
            if tmp.exists():
                tmp.unlink()

    def _build_new(self, plan: OfficeWritePlan) -> bytes:
        if plan.filename.lower().endswith(".xlsx"):
            return self._new_xlsx(dict(plan.cells))
        return self._new_docx(list(plan.paragraphs))

    @staticmethod
    def _new_xlsx(cells: dict[str, str]) -> bytes:
        rows: dict[int, list[str]] = {}
        for ref, value in cells.items():
            rows.setdefault(_row_number(ref), []).append(_xlsx_cell_xml(ref, value))
        row_xml = []
        for row_num in sorted(rows):
            row_xml.append(f'<row r="{row_num}">{"".join(rows[row_num])}</row>')
        sheet = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_xml)}</sheetData></worksheet>'
        )
        workbook = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
        )
        workbook_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>'
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>'
        )
        types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>"
        )
        return _zip_bytes(
            {
                "[Content_Types].xml": types.encode("utf-8"),
                "_rels/.rels": root_rels.encode("utf-8"),
                "xl/workbook.xml": workbook.encode("utf-8"),
                "xl/_rels/workbook.xml.rels": workbook_rels.encode("utf-8"),
                "xl/worksheets/sheet1.xml": sheet.encode("utf-8"),
            }
        )

    @staticmethod
    def _new_docx(paragraphs: list[str]) -> bytes:
        body = "".join(_docx_paragraph_xml(text) for text in paragraphs) + "<w:sectPr/>"
        document = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body>{body}</w:body></w:document>"
        )
        root_rels = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="word/document.xml"/></Relationships>'
        )
        types = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>"
        )
        return _zip_bytes(
            {
                "[Content_Types].xml": types.encode("utf-8"),
                "_rels/.rels": root_rels.encode("utf-8"),
                "word/document.xml": document.encode("utf-8"),
            }
        )

    def _edit_xlsx_cells(self, path: Path, cells: dict[str, str]) -> bytes:
        try:
            with zipfile.ZipFile(path) as archive:
                contents = {info.filename: archive.read(info.filename) for info in archive.infolist()}
        except zipfile.BadZipFile as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc
        sheet_name = next(
            (name for name in contents if name.startswith("xl/worksheets/") and name.endswith(".xml")),
            None,
        )
        if not sheet_name:
            raise ValueError("Workbook has no worksheet to edit.")
        try:
            root = ET.fromstring(contents[sheet_name])
        except ET.ParseError as exc:
            raise ValueError("The Office document contains invalid XML.") from exc
        ns = NS["main"]
        sheet_data = root.find(f"{{{ns}}}sheetData")
        if sheet_data is None:
            sheet_data = ET.SubElement(root, f"{{{ns}}}sheetData")
        rows = {row.attrib.get("r"): row for row in sheet_data.findall(f"{{{ns}}}row")}
        for ref, value in cells.items():
            row_key = str(_row_number(ref))
            row = rows.get(row_key)
            if row is None:
                row = ET.SubElement(sheet_data, f"{{{ns}}}row", {"r": row_key})
                rows[row_key] = row
            cell = None
            for node in row.findall(f"{{{ns}}}c"):
                if node.attrib.get("r", "").upper() == ref:
                    cell = node
                    break
            if cell is None:
                cell = ET.SubElement(row, f"{{{ns}}}c", {"r": ref})
            _apply_cell_value(cell, value, ns)
        ET.register_namespace("", ns)
        xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        contents[sheet_name] = xml
        return _zip_bytes(contents)

    def _append_docx(self, path: Path, paragraphs: list[str]) -> bytes:
        contents = self._read_zip_or_raise(path)
        try:
            root = ET.fromstring(contents["word/document.xml"])
        except KeyError as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc
        except ET.ParseError as exc:
            raise ValueError("The Office document contains invalid XML.") from exc
        ns = NS["word"]
        body = root.find(f"{{{ns}}}body")
        if body is None:
            body = ET.SubElement(root, f"{{{ns}}}body")
        sect = body.find(f"{{{ns}}}sectPr")
        for text in paragraphs:
            paragraph = ET.Element(f"{{{ns}}}p")
            run = ET.SubElement(paragraph, f"{{{ns}}}r")
            node = ET.SubElement(run, f"{{{ns}}}t")
            node.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            node.text = text
            if sect is not None:
                sect_index = list(body).index(sect)
                body.insert(sect_index, paragraph)
            else:
                body.append(paragraph)
        ET.register_namespace("w", ns)
        contents["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return _zip_bytes(contents)

    def _replace_docx(self, path: Path, find: str, replace: str) -> bytes:
        contents = self._read_zip_or_raise(path)
        try:
            root = ET.fromstring(contents["word/document.xml"])
        except KeyError as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc
        except ET.ParseError as exc:
            raise ValueError("The Office document contains invalid XML.") from exc
        changed = 0
        for node in root.iter(f"{{{NS['word']}}}t"):
            if node.text and find in node.text:
                node.text = node.text.replace(find, replace, 8)
                changed += 1
            if changed >= 40:
                break
        if changed == 0:
            raise ValueError("That text was not found in the document.")
        ET.register_namespace("w", NS["word"])
        contents["word/document.xml"] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return _zip_bytes(contents)

    @staticmethod
    def _read_zip_or_raise(path: Path) -> dict[str, bytes]:
        try:
            with zipfile.ZipFile(path) as archive:
                return {info.filename: archive.read(info.filename) for info in archive.infolist()}
        except zipfile.BadZipFile as exc:
            raise ValueError("The Office file is damaged or is not a valid .xlsx/.docx archive.") from exc


def _xlsx_cell_xml(ref: str, value: str) -> str:
    if _is_number(value):
        return f'<c r="{escape(ref)}"><v>{escape(value)}</v></c>'
    return (
        f'<c r="{escape(ref)}" t="inlineStr"><is><t xml:space="preserve">'
        f"{escape(value)}</t></is></c>"
    )


def _docx_paragraph_xml(text: str) -> str:
    return (
        "<w:p><w:r><w:t xml:space=\"preserve\">"
        f"{escape(text)}</w:t></w:r></w:p>"
    )


def _apply_cell_value(cell: ET.Element, value: str, ns: str) -> None:
    for child in list(cell):
        cell.remove(child)
    if _is_number(value):
        cell.attrib.pop("t", None)
        node = ET.SubElement(cell, f"{{{ns}}}v")
        node.text = value
        return
    cell.set("t", "inlineStr")
    inline = ET.SubElement(cell, f"{{{ns}}}is")
    text_node = ET.SubElement(inline, f"{{{ns}}}t")
    text_node.text = value
