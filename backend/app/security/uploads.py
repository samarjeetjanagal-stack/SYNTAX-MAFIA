"""Upload validation by content sniffing (never trust the extension alone)."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePath

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"
MD = "text/markdown"

MAX_ZIP_ENTRIES = 1000
MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024
MAX_ZIP_RATIO = 200


class UploadRejected(Exception):
    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


def safe_filename(name: str) -> str:
    """A display-safe base name: no directories, no control or shell characters."""
    base = PurePath(str(name or "").replace("\\", "/")).name
    base = re.sub(r"[^A-Za-z0-9._ \-()]+", "_", base).strip(" .")
    base = re.sub(r"_+", "_", base)
    return (base or "upload")[:120]


def _ext(file_name: str) -> str:
    n = str(file_name or "").lower()
    return n.rsplit(".", 1)[-1] if "." in n else ""


def _check_docx_zip(data: bytes) -> None:
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except (zipfile.BadZipFile, ValueError) as e:
        raise UploadRejected(f"corrupt DOCX archive: {e}", 400)
    infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise UploadRejected("DOCX archive has too many entries (zip bomb guard)", 400)
    total = sum(i.file_size for i in infos)
    if total > MAX_ZIP_UNCOMPRESSED:
        raise UploadRejected("DOCX archive expands too large (zip bomb guard)", 400)
    compressed = sum(i.compress_size for i in infos) or 1
    if total / compressed > MAX_ZIP_RATIO and total > 5 * 1024 * 1024:
        raise UploadRejected("DOCX archive compression ratio is suspicious (zip bomb guard)", 400)
    names = {i.filename.lower() for i in infos}
    if "word/document.xml" not in names:
        raise UploadRejected("zip file is not a Word document", 415)
    if any("vbaproject" in n or "macros/" in n for n in names):
        raise UploadRejected("macro-enabled documents are not accepted", 415)


def sniff_media_type(data: bytes, file_name: str) -> str:
    """Media type decided by magic bytes; raises UploadRejected(415) when unsupported."""
    head = data[:1024]
    if head.lstrip()[:5] == b"%PDF-" or data[:4] == b"%PDF":
        return PDF
    if data[:4] == b"PK\x03\x04":
        _check_docx_zip(data)
        return DOCX
    ext = _ext(file_name)
    if ext in ("txt", "md", "markdown", "text"):
        if b"\x00" in data[:8192]:
            raise UploadRejected("binary content in a text upload", 415)
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            raise UploadRejected("text upload is not valid UTF-8", 415)
        return MD if ext in ("md", "markdown") else TXT
    if ext in ("pdf", "docx"):
        raise UploadRejected(f"file content does not match .{ext} (content sniffing failed)", 415)
    raise UploadRejected("unsupported file type (allowed: PDF, DOCX, TXT, MD)", 415)


def validate_upload(data: bytes, file_name: str, max_bytes: int) -> str:
    if not data:
        raise UploadRejected("empty file", 400)
    if len(data) > max_bytes:
        raise UploadRejected(f"file too large ({len(data)} bytes > {max_bytes})", 413)
    media = sniff_media_type(data, file_name)
    ext = _ext(file_name)
    expected = {"pdf": PDF, "docx": DOCX}
    if ext in expected and expected[ext] != media:
        raise UploadRejected(f"file content does not match .{ext}", 415)
    return media
