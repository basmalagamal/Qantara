"""Safe RFP document handling: type, size and content checks, server-chosen file names, text extraction.

Accepted: PDF (must start with %PDF-), DOCX (a ZIP holding word/document.xml), plain text (valid UTF-8).
The client's file name is kept for display only and never used to build a path.
"""
from __future__ import annotations

import io
import secrets
import zipfile
from dataclasses import dataclass
from pathlib import Path

ALLOWED = {".pdf": "pdf", ".docx": "docx", ".txt": "txt"}
MAX_TEXT_CHARS = 60_000
MIN_TEXT_CHARS = 50
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024  # zip-bomb guard


class DocumentError(ValueError):
    """`code` is a stable machine-readable reason; the UI translates it."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass
class ParsedDocument:
    kind: str
    text: str
    truncated: bool


def detect_kind(filename: str, data: bytes, max_bytes: int) -> str:
    if not data:
        raise DocumentError("file_empty")
    if len(data) > max_bytes:
        raise DocumentError("file_too_large")
    ext = Path(filename or "").suffix.lower()
    kind = ALLOWED.get(ext)
    if kind is None:
        raise DocumentError("file_type_not_allowed")
    if kind == "pdf" and not data.startswith(b"%PDF-"):
        raise DocumentError("file_content_mismatch")
    if kind == "docx":
        if not data.startswith(b"PK\x03\x04"):
            raise DocumentError("file_content_mismatch")
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = zf.namelist()
                if "word/document.xml" not in names:
                    raise DocumentError("file_content_mismatch")
                if sum(i.file_size for i in zf.infolist()) > MAX_DOCX_UNCOMPRESSED:
                    raise DocumentError("file_too_large")
        except zipfile.BadZipFile as exc:
            raise DocumentError("file_content_mismatch") from exc
    if kind == "txt":
        if b"\x00" in data:
            raise DocumentError("file_content_mismatch")
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentError("file_content_mismatch") from exc
    return kind


def extract_text(kind: str, data: bytes) -> str:
    try:
        if kind == "txt":
            return data.decode("utf-8")
        if kind == "pdf":
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                raise DocumentError("file_encrypted")
            return "\n\n".join((page.extract_text() or "") for page in reader.pages[:200])
        if kind == "docx":
            import docx

            document = docx.Document(io.BytesIO(data))
            parts = [p.text for p in document.paragraphs]
            for table in document.tables:
                for row in table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
            return "\n\n".join(parts)
    except DocumentError:
        raise
    except Exception as exc:  # malformed file: never echo parser internals or content
        raise DocumentError("file_unreadable") from exc
    raise DocumentError("file_type_not_allowed")


def parse_document(filename: str, data: bytes, max_bytes: int) -> ParsedDocument:
    kind = detect_kind(filename, data, max_bytes)
    text = extract_text(kind, data).strip()
    if len(text) < MIN_TEXT_CHARS:
        raise DocumentError("file_no_text")
    truncated = len(text) > MAX_TEXT_CHARS
    return ParsedDocument(kind=kind, text=text[:MAX_TEXT_CHARS], truncated=truncated)


def store_document(upload_dir: Path, kind: str, data: bytes) -> str:
    """Save under a random server-chosen name. Returns that name (never a user-controlled path)."""
    upload_dir.mkdir(parents=True, exist_ok=True)
    name = f"{secrets.token_hex(16)}.{kind}"
    (upload_dir / name).write_bytes(data)
    return name


def resolve_stored(upload_dir: Path, name: str) -> Path | None:
    path = (upload_dir / name).resolve()
    if path.parent != upload_dir.resolve() or not path.is_file():
        return None
    return path
