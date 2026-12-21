"""Read-only, bounded extraction from Office Open XML documents in a safe folder."""

from pathlib import Path
import posixpath
import re
import zipfile
import xml.etree.ElementTree as ET


MAX_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_PREVIEW_ROWS = 12
MAX_PREVIEW_CELLS = 180
MAX_TEXT_CHARS = 12_000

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
        if suffix not in (".xlsx", ".docx"):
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
