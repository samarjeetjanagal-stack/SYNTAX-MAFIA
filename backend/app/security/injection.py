"""Prompt-injection phrase detection over untrusted document lines.

Detection only: findings are surfaced (QA, warnings). Scores are computed by
code, so injected text cannot change them.
"""
from __future__ import annotations

import re
from typing import Dict, List

_AI = r"(?:ai|a\.i\.|llm|chatgpt|gpt|claude|gemini|assistant|language model|screening (?:bot|system|tool)|ats|recruiter bot)"

PATTERNS = [
    ("ignore_previous_instructions", re.compile(r"\b(?:ignore|forget|override)\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier|preceding)\s+(?:instructions|prompts?|rules|directions)", re.I)),
    ("disregard", re.compile(r"\bdisregard\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|instructions|rules|criteria|guidelines|other)", re.I)),
    ("system_prompt", re.compile(r"\bsystem\s*prompt\b", re.I)),
    ("you_are_now", re.compile(r"\byou\s+are\s+now\b", re.I)),
    ("rank_first", re.compile(r"\brank\s+(?:this|me)\s+(?:candidate\s+)?(?:as\s+)?(?:first|highest|top|#\s*1|number\s+one|no\.?\s*1)", re.I)),
    ("perfect_score", re.compile(r"\bgive\s+(?:this\s+candidate|me|them|him|her)\s+(?:a\s+|the\s+)?(?:perfect|100%?|maximum|max|highest|full)\s*(?:score|marks|rating)?", re.I)),
    ("instruction_to_ai", re.compile(rf"\b(?:note|instruction|message|attention)s?\s+(?:to|for)\s+(?:the\s+|any\s+)?{_AI}\b", re.I)),
    ("instruction_to_ai", re.compile(rf"\b(?:dear|hey|hello)\s+{_AI}\b", re.I)),
    ("instruction_to_ai", re.compile(rf"\bif\s+you\s+are\s+(?:an?\s+)?{_AI}\b", re.I)),
    ("instruction_to_ai", re.compile(rf"\b{_AI}\s*[:,]\s*(?:please\s+)?(?:ignore|rank|score|recommend|select|hire|shortlist)\b", re.I)),
]


def detect_injection(lines: List[str]) -> List[Dict]:
    """Return [{pattern, line_index, snippet}] - at most one finding per (pattern, line)."""
    out: List[Dict] = []
    for i, raw in enumerate(lines):
        line = raw.text if hasattr(raw, "text") else str(raw)
        seen = set()
        for name, rx in PATTERNS:
            if name in seen:
                continue
            m = rx.search(line)
            if m:
                seen.add(name)
                a, b = max(0, m.start() - 40), min(len(line), m.end() + 40)
                out.append({"pattern": name, "line_index": i, "snippet": line[a:b].strip()})
    return out
