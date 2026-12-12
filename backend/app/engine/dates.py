"""Date and duration parsing for resumes.

All durations are computed in whole months. A year-only date ("2019") is kept
at year precision and flagged, because "2019 - 2021" can mean anything from
13 to 35 months; we use the midpoint convention (Jan..Jan) and say so.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from typing import List, Optional, Tuple

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_RE = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_PRESENT_RE = r"(?:present|current(?:ly)?|now|till\s+date|to\s+date|ongoing|today)"
_YEAR_RE = r"(?:19[5-9]\d|20[0-4]\d)"

# One date token: "Jan 2020", "January, 2020", "01/2020", "1/2020", "2020-01", "2020/01", "2020"
DATE_TOKEN = (
    rf"(?:{_MONTH_RE}\.?\s*,?\s*'?{_YEAR_RE}"
    rf"|(?:0?[1-9]|1[0-2])\s*[/\-.]\s*{_YEAR_RE}"
    rf"|{_YEAR_RE}\s*[/\-.]\s*(?:0?[1-9]|1[0-2])(?!\d)"
    rf"|{_YEAR_RE})"
)
RANGE_RE = re.compile(
    rf"(?P<start>{DATE_TOKEN})\s*(?:-|–|—|to|until|till|through|→|~)\s*(?P<end>{DATE_TOKEN}|{_PRESENT_RE})",
    re.IGNORECASE,
)
SINGLE_RE = re.compile(rf"(?P<d>{DATE_TOKEN})", re.IGNORECASE)


def reference_date() -> date:
    """'Today' for duration maths. Pin with REFERENCE_DATE=YYYY-MM-DD for reproducible runs."""
    raw = os.environ.get("REFERENCE_DATE")
    if raw:
        y, m, d = (int(x) for x in raw.split("-"))
        return date(y, m, d)
    return date.today()


@dataclass(frozen=True)
class YM:
    year: int
    month: Optional[int]  # None = year precision only

    def iso(self) -> str:
        return f"{self.year:04d}-{self.month:02d}" if self.month else f"{self.year:04d}"

    def ordinal(self, default_month: int = 1) -> int:
        return self.year * 12 + ((self.month or default_month) - 1)


def parse_date_token(tok: str) -> Optional[YM]:
    t = tok.strip().lower().replace(",", " ").replace("'", "")
    t = re.sub(r"\s+", " ", t)
    m = re.fullmatch(rf"({_MONTH_RE})\.?\s*({_YEAR_RE})", t)
    if m:
        key = m.group(1).rstrip(".")
        return YM(int(m.group(2)), MONTHS.get(key) or MONTHS[key[:3]])
    m = re.fullmatch(rf"(\d{{1,2}})\s*[/\-.]\s*({_YEAR_RE})", t)
    if m:
        return YM(int(m.group(2)), int(m.group(1)))
    m = re.fullmatch(rf"({_YEAR_RE})\s*[/\-.]\s*(\d{{1,2}})", t)
    if m:
        return YM(int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(rf"({_YEAR_RE})", t)
    if m:
        return YM(int(m.group(1)), None)
    return None


@dataclass(frozen=True)
class DateRange:
    start: YM
    end: Optional[YM]  # None when current
    is_current: bool
    raw: str
    span: Tuple[int, int]

    @property
    def year_precision(self) -> bool:
        return self.start.month is None or (self.end is not None and self.end.month is None)

    def months(self, today: Optional[date] = None) -> Optional[int]:
        today = today or reference_date()
        end_ord = (today.year * 12 + today.month - 1) if self.is_current else self.end.ordinal(default_month=1)  # type: ignore[union-attr]
        start_ord = self.start.ordinal(default_month=1)
        if end_ord < start_ord:
            return None
        # inclusive of both months when both have month precision ("Jan-Mar" = 3 months)
        inclusive = 1 if (self.start.month and (self.is_current or (self.end and self.end.month))) else 0
        return end_ord - start_ord + inclusive

    def interval(self, today: Optional[date] = None) -> Optional[Tuple[int, int]]:
        """Half-open [start, end) month ordinals for overlap merging."""
        n = self.months(today)
        if n is None:
            return None
        s = self.start.ordinal(default_month=1)
        return (s, s + n)


def find_date_ranges(text: str) -> List[DateRange]:
    out: List[DateRange] = []
    for m in RANGE_RE.finditer(text):
        start = parse_date_token(m.group("start"))
        end_raw = m.group("end")
        if start is None:
            continue
        if re.fullmatch(_PRESENT_RE, end_raw.strip(), re.IGNORECASE):
            out.append(DateRange(start, None, True, m.group(0), m.span()))
            continue
        end = parse_date_token(end_raw)
        if end is None:
            continue
        if end.ordinal(12) < start.ordinal(1):
            continue  # reversed range: not a date range (or a typo); caller may flag
        out.append(DateRange(start, end, False, m.group(0), m.span()))
    return out


def find_single_dates(text: str) -> List[Tuple[YM, Tuple[int, int]]]:
    out = []
    for m in SINGLE_RE.finditer(text):
        ym = parse_date_token(m.group("d"))
        if ym:
            out.append((ym, m.span()))
    return out


def merge_months(intervals: List[Tuple[int, int]]) -> int:
    """Total months covered by a set of half-open intervals, overlaps counted once."""
    if not intervals:
        return 0
    ivs = sorted(intervals)
    total, (cs, ce) = 0, ivs[0]
    for s, e in ivs[1:]:
        if s <= ce:
            ce = max(ce, e)
        else:
            total += ce - cs
            cs, ce = s, e
    return total + (ce - cs)


def gaps_between(intervals: List[Tuple[int, int]], min_gap_months: int = 6) -> List[Tuple[int, int]]:
    """Employment gaps (in month ordinals) longer than min_gap_months between merged intervals."""
    if not intervals:
        return []
    ivs = sorted(intervals)
    merged = [list(ivs[0])]
    for s, e in ivs[1:]:
        if s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    gaps = []
    for (_, e1), (s2, _) in zip(merged, merged[1:]):
        if s2 - e1 >= min_gap_months:
            gaps.append((e1, s2))
    return gaps


def ordinal_to_iso(o: int) -> str:
    return f"{o // 12:04d}-{o % 12 + 1:02d}"
