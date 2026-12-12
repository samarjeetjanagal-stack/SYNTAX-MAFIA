"""Document parsing: PDF / DOCX / TXT / MD bytes -> SourceDocument (numbered lines)."""
from __future__ import annotations

import hashlib
import io
import re
from typing import List, Tuple

from ..schemas.resume import DocumentLine, SourceDocument
from .text import clean_line

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

_LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl", "\ufb05": "st", "\ufb06": "st",
    "\u2010": "-", "\u2011": "-", "\u00ad": "",
}


class ParseError(Exception):
    pass


def _fix(s: str) -> str:
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    return clean_line(s)


def _media_type(data: bytes, file_name: str) -> str:
    if data[:1024].lstrip()[:5] == b"%PDF-":
        return PDF
    if data[:4] == b"PK\x03\x04":
        return DOCX
    return "text/markdown" if file_name.lower().endswith((".md", ".markdown")) else "text/plain"


def _parse_pdf(data: bytes, max_pages: int) -> Tuple[List[Tuple[str, int]], int, List[str]]:
    from pypdf import PdfReader

    warnings: List[str] = []
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ParseError(f"corrupt or unreadable PDF: {e}")
    if reader.is_encrypted:
        raise ParseError("encrypted PDF not supported")
    try:
        n = len(reader.pages)
    except Exception as e:  # noqa: BLE001
        raise ParseError(f"corrupt PDF: {e}")
    if n > max_pages:
        raise ParseError(f"PDF has {n} pages (limit {max_pages})")
    out: List[Tuple[str, int]] = []
    for p, page in enumerate(reader.pages, start=1):
        try:
            txt = page.extract_text() or ""
        except Exception as e:  # noqa: BLE001
            warnings.append(f"page {p}: text extraction failed ({type(e).__name__})")
            continue
        for raw in txt.splitlines():
            out.append((raw, p))
    return out, n, warnings


def _parse_docx(data: bytes) -> Tuple[List[Tuple[str, int]], int, List[str]]:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise ParseError(f"corrupt or unreadable DOCX: {e}")
    out: List[Tuple[str, int]] = []
    body = d.element.body
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            for raw in Paragraph(child, d).text.splitlines():
                out.append((raw, 1))
        elif tag == "tbl":
            for row in Table(child, d).rows:
                cells, seen = [], set()
                for c in row.cells:
                    t = c.text.strip()
                    if t and id(c._tc) not in seen:
                        seen.add(id(c._tc))
                        cells.append(t.replace("\n", " "))
                if cells:
                    out.append((" | ".join(cells), 1))
    return out, 1, []


def _parse_text(data: bytes) -> Tuple[List[Tuple[str, int]], int, List[str]]:
    try:
        s = data.decode("utf-8-sig")
        w: List[str] = []
    except UnicodeDecodeError:
        s = data.decode("latin-1")
        w = ["decoded as latin-1"]
    return [(raw, 1) for raw in s.splitlines()], 1, w


def parse_document(data: bytes, file_name: str, document_id: str, *, max_pages: int = 20) -> SourceDocument:
    media = _media_type(data, file_name)
    if media == PDF:
        raw, pages, warnings = _parse_pdf(data, max_pages)
    elif media == DOCX:
        raw, pages, warnings = _parse_docx(data)
    else:
        raw, pages, warnings = _parse_text(data)
    lines: List[DocumentLine] = []
    for txt, page in raw:
        t = _fix(txt)
        if media == "text/markdown":
            t = re.sub(r"^#{1,6}\s+", "", t)
            t = re.sub(r"\*\*(.+?)\*\*", r"\1", t).strip()
        if t:
            lines.append(DocumentLine(index=len(lines), text=t, page=page))
    if not lines:
        raise ParseError("no extractable text (scanned image? OCR not supported)")
    return SourceDocument(
        document_id=document_id,
        file_name=file_name,
        media_type=media,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
        pages=pages,
        lines=lines,
        parse_warnings=warnings,
    )
