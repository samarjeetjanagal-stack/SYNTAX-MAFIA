"""Text utilities shared by every agent: normalization and evidence creation."""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional, Sequence

from ..schemas.common import Evidence

_WS = re.compile(r"\s+")
_BULLET = re.compile(r"^\s*(?:[•●▪◦‣∙·*\-–—>»]|\d{1,2}[.)])\s+")


def normalize(s: str) -> str:
    """Lowercase, strip accents, collapse whitespace. Keeps + # . for skills like C++, C#, Node.js."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower().replace(" ", " ")
    return _WS.sub(" ", s).strip()


def strip_bullet(line: str) -> str:
    return _BULLET.sub("", line).strip()


def is_bullet(line: str) -> bool:
    return bool(_BULLET.match(line))


def clean_line(s: str) -> str:
    s = s.replace(" ", " ").replace("\t", " ")
    s = "".join(ch for ch in s if ch == "\n" or unicodedata.category(ch)[0] != "C")
    return _WS.sub(" ", s).strip()


def make_evidence(
    lines: Sequence,
    start: int,
    end: Optional[int] = None,
    *,
    doc_id: str,
    source: str = "resume",
    section: Optional[str] = None,
    max_chars: int = 400,
) -> Evidence:
    """Build an Evidence for lines[start..end] (inclusive). `lines` items may be
    DocumentLine objects or plain strings."""
    end = start if end is None else end
    start = max(0, min(start, len(lines) - 1))
    end = max(start, min(end, len(lines) - 1))
    texts = [(l.text if hasattr(l, "text") else str(l)) for l in lines[start : end + 1]]
    text = " ".join(t.strip() for t in texts if t.strip())
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    return Evidence(source=source, doc_id=doc_id, section=section, line_start=start, line_end=end, text=text)


def dedupe_evidence(items: Iterable[Evidence], limit: int = 5) -> List[Evidence]:
    seen, out = set(), []
    for e in items:
        k = e.key()
        if k in seen:
            continue
        seen.add(k)
        out.append(e)
        if len(out) >= limit:
            break
    return out


def find_in_lines(lines: Sequence, needle: str) -> List[int]:
    """Indices of lines that contain `needle` (normalized, word-bounded where possible)."""
    n = normalize(needle)
    if not n:
        return []
    pat = re.compile(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])")
    out = []
    for i, l in enumerate(lines):
        t = normalize(l.text if hasattr(l, "text") else str(l))
        if pat.search(t):
            out.append(i)
    return out


def tokens(s: str) -> List[str]:
    return re.findall(r"[a-z0-9+#.]+", normalize(s))
