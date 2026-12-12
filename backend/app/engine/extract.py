"""Rule-based extraction: SourceDocument -> CandidateProfile.

Every extracted value carries Evidence copied from document lines. Lines about
protected attributes (DOB, gender, religion, ...) are ignored entirely.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Set, Tuple

from ..schemas.common import Evidence, ExtractionMethod
from ..schemas.resume import (
    CandidateProfile,
    CertificationEntry,
    ContactInfo,
    EducationEntry,
    ExperienceEntry,
    ExtractionReport,
    FieldValue,
    ProjectEntry,
    Section,
    SkillMention,
    SourceDocument,
)
from . import dates
from .sections import detect_sections, heading_name
from .taxonomy import get_taxonomy
from ..security.injection import detect_injection
from .text import dedupe_evidence, is_bullet, make_evidence, normalize, strip_bullet

# ----------------------------------------------------------------- patterns
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w])(\+?\d[\d\s\-().]{7,18}\d)(?![\w])")
LINK_RE = re.compile(
    r"(?:https?://[^\s|,;]+|(?:www\.)?(?:linkedin\.com|github\.com|gitlab\.com)/[^\s|,;]+)", re.I
)
LOCATION_RE = re.compile(r"^\s*(?:location|address|city|based in)\s*[:\-]\s*(.+)$", re.I)

PROTECTED_RE = re.compile(
    r"(?:\b(?:date\s+of\s+birth|d\.?\s?o\.?\s?b\.?|birth\s*date|gender|sex|marital\s+status|nationality|religion|caste"
    r"|father'?s\s+name|mother'?s\s+name|husband'?s\s+name|spouse)\b\s*[:\-]"
    r"|^\s*age\s*[:\-]|\bphotograph\b|^\s*photo\s*[:\-]?\s*$|^\s*(?:male|female)\s*$)",
    re.I,
)

TITLE_WORDS = re.compile(
    r"\b(?:engineer|developer|analyst|manager|intern|internship|scientist|consultant|lead|architect|designer|specialist"
    r"|administrator|admin|associate|director|officer|head|executive|coordinator|programmer|tester|trainee|founder"
    r"|co-founder|cto|ceo|vp|president|researcher|assistant|technician|devops|sre|owner|freelancer|freelance|member"
    r"|instructor|teacher|lecturer|professor|fellow|apprentice|representative|supervisor|strategist|writer|editor"
    r"|accountant|advisor|partner|principal|staff|sde|swe)\b",
    re.I,
)
COMPANY_HINT = re.compile(
    r"\b(?:inc|ltd|llc|llp|limited|pvt|private|corp|corporation|technologies|solutions|systems|labs|group|company"
    r"|consulting|services|software|bank|university|institute|studio|ventures|global|india)\b\.?",
    re.I,
)

_NB = r"(?<![A-Za-z])"
_NA = r"(?![A-Za-z])"
DEGREES: List[Tuple[str, re.Pattern]] = [
    ("doctorate", re.compile(_NB + r"(?:Ph\.?\s?D\.?|PhD|Doctorate|Doctor of [A-Z][a-z]+)" + _NA)),
    ("masters", re.compile(_NB + r"(?:M\.?\s?Tech|M\.\s?E\.|M\.?\s?Sc\.?|M\.S\.|MS|MBA|M\.B\.A\.?|MCA|M\.?\s?Com|M\.A\.|MA"
                            r"|Master(?:'s|s)?(?:\s+(?:of|in)\s+[A-Z][A-Za-z&\s]+)?|Masters)" + _NA)),
    ("bachelors", re.compile(_NB + r"(?:B\.?\s?Tech|B\.\s?E\.?|BE|B\.?\s?Sc\.?|B\.S\.|BS|B\.A\.|BA|BCA|BBA|B\.?\s?Com"
                              r"|Bachelor(?:'s|s)?(?:\s+(?:of|in)\s+[A-Z][A-Za-z&\s]+)?)" + _NA)),
    ("associate", re.compile(_NB + r"Associate(?:'s)?\s+(?:of|in|degree)" + _NA)),
    ("diploma", re.compile(_NB + r"(?:Diploma|PG Diploma)" + _NA, re.I)),
    ("high_school", re.compile(_NB + r"(?:12th|10th|HSC|SSC|Higher Secondary|Senior Secondary|High School|Class XII|Class X"
                                r"|Intermediate|PUC|Pre-University)" + _NA, re.I)),
]
INSTITUTION_RE = re.compile(
    r"\b(?:University|College|Institute|IIT|NIT|IIIT|BITS|School|Academy|Polytechnic|Vidyalaya|Vidyapeeth|Universidad)\b"
)
GRADE_RE = re.compile(
    r"(?:\b(?:CGPA|GPA|CPI|SGPA|Percentage|Grade|Score)\b\s*[:\-]?\s*\d{1,3}(?:\.\d+)?(?:\s*/\s*\d{1,3}(?:\.\d+)?)?%?"
    r"|\b\d{1,3}(?:\.\d+)?\s*/\s*10(?:\.0)?\s*(?:CGPA|GPA)?|\b\d{2}(?:\.\d+)?\s*%)",
    re.I,
)
_CERT_LEVEL = re.compile(
    r"(associate|professional|practitioner|specialty|expert|fundamentals|foundation|advanced|level\s*\d+|\d{1,2})\b",
    re.IGNORECASE,
)
ISSUERS = [
    ("Amazon Web Services", r"\b(?:AWS|Amazon Web Services|Amazon)\b"),
    ("Microsoft", r"\b(?:Microsoft|Azure)\b"),
    ("Google", r"\b(?:Google|GCP)\b"),
    ("Oracle", r"\bOracle\b"),
    ("Cisco", r"\b(?:Cisco|CCNA|CCNP)\b"),
    ("Coursera", r"\bCoursera\b"),
    ("Udemy", r"\bUdemy\b"),
    ("edX", r"\bedX\b"),
    ("PMI", r"\b(?:PMI|Project Management Institute|PMP)\b"),
    ("Scrum Alliance", r"\bScrum Alliance\b"),
    ("Scrum.org", r"\bScrum\.org\b"),
    ("CompTIA", r"\bCompTIA\b"),
    ("Linux Foundation", r"\b(?:Linux Foundation|CNCF)\b"),
    ("HashiCorp", r"\bHashiCorp\b"),
    ("Salesforce", r"\bSalesforce\b"),
    ("IBM", r"\bIBM\b"),
    ("Meta", r"\bMeta\b"),
    ("NPTEL", r"\bNPTEL\b"),
    ("Databricks", r"\bDatabricks\b"),
    ("Snowflake", r"\bSnowflake\b"),
    ("ISC2", r"\b(?:ISC2|\(ISC\)2|CISSP)\b"),
    ("ISACA", r"\b(?:ISACA|CISA|CISM)\b"),
    ("Red Hat", r"\bRed Hat\b"),
    ("Kubernetes (CNCF)", r"\b(?:CKA|CKAD)\b"),
    ("DeepLearning.AI", r"\bDeepLearning\.AI\b"),
    ("Tableau", r"\bTableau\b"),
]
CRED_RE = re.compile(r"\b(?:credential|cert(?:ificate)?|license|licence)\s*(?:id|no\.?|number|#)\s*[:#\-]?\s*([A-Za-z0-9\-]{4,})", re.I)
SEP_RE = re.compile(r"\s+(?:\||–|—|-|·|•)\s+|\s*\|\s*|\t")

_DESC_LABEL = re.compile(r"^(?:tech|technologies|tools|stack|tech stack|built with|skills|role|link|github)\s*:", re.I)
SKILL_CONTEXT = {"experience": "experience", "projects": "project", "summary": "summary", "certifications": "certification"}


def _t(line) -> str:
    return line.text if hasattr(line, "text") else str(line)


def _strip_dates(s: str) -> str:
    for r in dates.find_date_ranges(s):
        s = s.replace(r.raw, " ")
    s = re.sub(r"\(\s*\)", " ", s)
    return re.sub(r"\s+", " ", s).strip(" ,|–—-·•()\t")


def _split_parts(s: str) -> List[str]:
    if re.search(r"\s(?:at|@)\s", s):
        a, b = re.split(r"\s(?:at|@)\s", s, maxsplit=1)
        return [a.strip(" ,"), b.strip(" ,")]
    parts = [p.strip(" ,") for p in SEP_RE.split(s) if p and p.strip(" ,")]
    if len(parts) == 1 and s.count(",") >= 1:
        parts = [p.strip() for p in s.split(",") if p.strip()]
    return parts


# ----------------------------------------------------------------- extractor
class _Ctx:
    def __init__(self, doc: SourceDocument):
        self.doc = doc
        self.lines = doc.lines
        self.texts = [l.text for l in doc.lines]
        self.protected: Set[int] = {i for i, t in enumerate(self.texts) if PROTECTED_RE.search(t)}
        self.sections = detect_sections(self.lines)
        self.sec_of: Dict[int, str] = {}
        for s in self.sections:
            for i in range(s.line_start, s.line_end + 1):
                self.sec_of.setdefault(i, s.name)
        self.headings: Set[int] = {i for i, t in enumerate(self.texts) if heading_name(t)}
        self.injection: Set[int] = {f["line_index"] for f in detect_injection(self.texts)}
        self.used: Set[int] = set()

    def ev(self, start: int, end: Optional[int] = None, section: Optional[str] = None) -> Evidence:
        return make_evidence(self.lines, start, end, doc_id=self.doc.document_id, section=section)

    def section_lines(self, name: str) -> List[List[int]]:
        out = []
        for s in self.sections:
            if s.name == name:
                idx = [i for i in range(s.line_start, s.line_end + 1)
                       if i not in self.protected and i not in self.headings and i not in self.injection]
                if idx:
                    out.append(idx)
        return out


def _contact(c: _Ctx) -> ContactInfo:
    info = ContactInfo()
    header = [i for i in range(len(c.texts)) if c.sec_of.get(i) == "header" and i not in c.protected]
    search_idx = [i for i in range(len(c.texts)) if i not in c.protected]
    for i in search_idx:
        m = EMAIL_RE.search(c.texts[i])
        if m:
            info.email = FieldValue(value=m.group(0), confidence=0.98, evidence=[c.ev(i, section=c.sec_of.get(i))])
            c.used.add(i)
            break
    for i in search_idx:
        t = c.texts[i]
        for m in PHONE_RE.finditer(t):
            raw = m.group(1).strip()
            digits = re.sub(r"\D", "", raw)
            if not (10 <= len(digits) <= 15) or dates.find_date_ranges(raw):
                continue
            if re.fullmatch(r"(?:19|20)\d{2}\D+(?:19|20)\d{2}.*", raw):
                continue
            info.phone = FieldValue(value=raw, confidence=0.9, evidence=[c.ev(i, section=c.sec_of.get(i))])
            c.used.add(i)
            break
        if info.phone:
            break
    seen = set()
    for i in search_idx:
        for m in LINK_RE.finditer(c.texts[i]):
            v = m.group(0).rstrip(".)")
            if v.lower() in seen or "@" in v:
                continue
            seen.add(v.lower())
            info.links.append(FieldValue(value=v, confidence=0.95, evidence=[c.ev(i, section=c.sec_of.get(i))]))
            c.used.add(i)
    for i in header or search_idx[:3]:
        m = LOCATION_RE.match(c.texts[i])
        if m:
            info.location = FieldValue(value=m.group(1).strip(), confidence=0.7, evidence=[c.ev(i, section="header")])
            c.used.add(i)
            break
    # name: first plausible line near the top
    cand = header[:8] if header else search_idx[:5]
    for i in cand:
        first = re.split(r"\s*[|•·,]\s*|\s+[–—-]\s+", c.texts[i])[0].strip()
        first = re.sub(r"^(?:name\s*[:\-]\s*)", "", first, flags=re.I)
        words = first.split()
        if not (2 <= len(words) <= 4) or "@" in first or re.search(r"\d", first) or heading_name(first):
            continue
        if not all(re.fullmatch(r"[A-Z][A-Za-z'.\-]*|[A-Z]\.?", w) for w in words):
            continue
        if TITLE_WORDS.search(first) or "resume" in first.lower() or "curriculum" in first.lower():
            continue
        info.name = FieldValue(value=first, confidence=0.9 if c.sec_of.get(i) == "header" else 0.7,
                               evidence=[c.ev(i, section="header")])
        c.used.add(i)
        break
    return info


def _mentions_in(c: _Ctx, idxs: Sequence[int], *, list_ok: bool = False) -> List[str]:
    tax = get_taxonomy()
    out: List[str] = []
    for i in idxs:
        t = c.texts[i]
        cs_ok = list_ok or ("," in t or "|" in t)
        for m in tax.find_mentions(t, allow_case_sensitive=cs_ok):
            if m.skill_id not in out:
                out.append(m.skill_id)
    return out


def _parse_title_company(header: List[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """(title, company, location) from header texts (dates already stripped)."""
    parts: List[str] = []
    for h in header:
        parts.extend(_split_parts(h) if len(header) == 1 else [h])
    if len(header) > 1 and len(parts) == 2:
        pass
    elif len(header) > 1:
        parts = []
        for h in header:
            parts.extend(_split_parts(h))
    parts = [p for p in parts if p]
    if not parts:
        return None, None, None
    joined_first = header[0] if header else ""
    if re.search(r"\s(?:at|@)\s", joined_first):
        a, b = _split_parts(joined_first)[:2]
        loc = parts[2] if len(parts) > 2 else None
        return a, b, loc
    if len(parts) == 1:
        p = parts[0]
        if TITLE_WORDS.search(p):
            return p, None, None
        return None, p, None
    a, b = parts[0], parts[1]
    loc = parts[2] if len(parts) > 2 and len(parts[2]) < 40 else None
    a_title, b_title = bool(TITLE_WORDS.search(a)), bool(TITLE_WORDS.search(b))
    if b_title and not a_title:
        return b, a, loc
    if a_title and b_title and COMPANY_HINT.search(a) and not COMPANY_HINT.search(b):
        return b, a, loc
    return a, b, loc


def _is_header_like(t: str) -> bool:
    if is_bullet(t):
        return False
    if len(t) > 100 or len(t.split()) > 14:
        return False
    if t.endswith(".") and not dates.find_date_ranges(t):
        return False
    return True


def _experience(c: _Ctx, groups: List[List[int]], require_dates: bool = False) -> Tuple[List[ExperienceEntry], List[Tuple[int, int]]]:
    tax = get_taxonomy()
    entries: List[ExperienceEntry] = []
    intervals: List[Tuple[int, int]] = []
    blocks: List[List[int]] = []
    for idx in groups:
        cur: List[int] = []
        cur_has_body = cur_has_date = False
        for k, i in enumerate(idx):
            t = c.texts[i]
            has_date = bool(dates.find_date_ranges(t))
            header_like = _is_header_like(t)
            nxt = c.texts[idx[k + 1]] if k + 1 < len(idx) else ""
            start_new = False
            if cur and header_like and cur_has_body and (
                has_date or TITLE_WORDS.search(t) or COMPANY_HINT.search(t)
                or (_is_header_like(nxt) and dates.find_date_ranges(nxt))
            ):
                start_new = True
            elif cur and has_date and cur_has_date:
                start_new = True
            if start_new:
                blocks.append(cur)
                cur, cur_has_body, cur_has_date = [], False, False
            cur.append(i)
            cur_has_date = cur_has_date or has_date
            if not header_like:
                cur_has_body = True
        if cur:
            blocks.append(cur)
    for blk in blocks:
        header_idx: List[int] = []
        header_parts = 0
        for i in blk:
            if not _is_header_like(c.texts[i]) or len(header_idx) >= 3:
                break
            # a header is complete once it holds the dates and at least title + company; later short lines are the
            # role body (DOCX bullets carry no bullet character, so they look header-like)
            if header_idx and header_parts >= 2 and any(dates.find_date_ranges(c.texts[j]) for j in header_idx):
                break
            header_idx.append(i)
            header_parts += len([p for p in _split_parts(_strip_dates(c.texts[i]) or "") if p])
        rng = None
        for i in header_idx or blk:
            r = dates.find_date_ranges(c.texts[i])
            if r:
                rng = r[0]
                break
        if rng is None:
            for i in blk:
                r = dates.find_date_ranges(c.texts[i])
                if r:
                    rng = r[0]
                    break
        if require_dates and rng is None:
            continue
        header_texts = [h for h in (_strip_dates(c.texts[i]) for i in header_idx) if h]
        title, company, loc = _parse_title_company(header_texts)
        if require_dates and not (title and TITLE_WORDS.search(title)):
            continue
        desc = [strip_bullet(c.texts[i]) for i in blk if i not in header_idx]
        flags: List[str] = []
        months = None
        start = end = None
        is_current = False
        if rng is None:
            flags.append("missing_dates")
        else:
            months = rng.months()
            start = rng.start.iso()
            end = None if rng.is_current else rng.end.iso()  # type: ignore[union-attr]
            is_current = rng.is_current
            if rng.year_precision:
                flags.append("year_precision")
            iv = rng.interval()
            if iv:
                intervals.append(iv)
        if not company:
            flags.append("missing_company")
        if not title:
            flags.append("missing_title")
        conf = 0.9 - 0.2 * sum(f.startswith("missing") for f in flags) - (0.05 if "year_precision" in flags else 0)
        skills = []
        for i in blk:
            t = c.texts[i]
            for m in tax.find_mentions(t, allow_case_sensitive=("," in t or "|" in t)):
                if m.skill_id not in skills:
                    skills.append(m.skill_id)
        entries.append(ExperienceEntry(
            title=title, company=company, location=loc, start=start, end=end, is_current=is_current,
            duration_months=months, description=desc, skills_mentioned=skills,
            confidence=round(max(0.3, conf), 2), flags=flags,
            evidence=[c.ev(blk[0], blk[-1], section="experience")],
        ))
        c.used.update(blk)
    return entries, intervals


def _degree(t: str) -> Optional[Tuple[str, re.Match]]:
    for level, rx in DEGREES:
        m = rx.search(t)
        if m:
            return level, m
    return None


def _loose_education_lines(c: _Ctx) -> List[List[int]]:
    """Resumes without an education heading: a line that names a degree AND an institution or a year, outside every
    other section's used lines, is an education entry ("B.S. in Computer Science, Fictional Coast University, 2018")."""
    out: List[List[int]] = []
    for i, t in enumerate(c.texts):
        if i in c.used or i in c.headings or i in c.protected or i in c.injection:
            continue
        if c.sec_of.get(i) not in ("header", "other", "summary", None):
            continue
        t2 = strip_bullet(t)
        if _degree(t2) and (INSTITUTION_RE.search(t2) or dates.find_single_dates(t2)) and len(t2.split()) <= 20:
            out.append([i])
    return out


def _education(c: _Ctx) -> List[EducationEntry]:
    out: List[EducationEntry] = []
    sections = c.section_lines("education") or _loose_education_lines(c)
    for idx in sections:
        groups: List[List[int]] = []
        cur: List[int] = []
        cur_deg = cur_inst = False
        for i in idx:
            t = strip_bullet(c.texts[i])
            d, inst = bool(_degree(t)), bool(INSTITUTION_RE.search(t))
            if cur and ((d and cur_deg) or (inst and cur_inst and not d)):
                groups.append(cur)
                cur, cur_deg, cur_inst = [], False, False
            cur.append(i)
            cur_deg, cur_inst = cur_deg or d, cur_inst or inst
        if cur:
            groups.append(cur)
        for g in groups:
            degree = level = field = inst = start = end = grade = None
            for i in g:
                t = strip_bullet(c.texts[i])
                if degree is None:
                    dm = _degree(t)
                    if dm:
                        level, m = dm
                        seg_parts = [p for p in re.split(r"\s*[|,(]\s*|\s+[–—-]\s+", t[m.start():]) if p]
                        seg = _strip_dates(seg_parts[0]) if seg_parts else m.group(0)
                        seg = GRADE_RE.sub("", seg).strip(" ,.-")
                        fm = re.search(r"\s+in\s+(.+)$", seg)
                        if fm:
                            degree, field = seg[: fm.start()].strip(), fm.group(1).strip(" .")
                        else:
                            om = re.match(r"((?:Bachelor|Master|Doctor)\S*\s+of\s+[A-Z][a-z]+)\s+(?:of\s+)?(.+)?$", seg)
                            degree = seg
                            if om and om.group(2):
                                degree, field = om.group(1), om.group(2).strip(" .")
                            elif re.search(r"\s+of\s+", seg) and level in ("bachelors", "masters", "doctorate"):
                                field = re.split(r"\s+of\s+", seg, maxsplit=1)[1].strip(" .")
                if inst is None:
                    for p in re.split(r"\s*\|\s*|\s+[–—-]\s+|,\s*", t):
                        if INSTITUTION_RE.search(p):
                            inst = _strip_dates(GRADE_RE.sub("", p)).strip(" ,.") or None
                            break
                if grade is None:
                    gm = GRADE_RE.search(t)
                    if gm:
                        grade = gm.group(0).strip()
                if end is None:
                    r = dates.find_date_ranges(t)
                    if r:
                        start = r[0].start.iso()
                        end = "present" if r[0].is_current else r[0].end.iso()  # type: ignore[union-attr]
                    else:
                        sd = [ym for ym, _ in dates.find_single_dates(GRADE_RE.sub("", t))]
                        if sd:
                            end = sd[-1].iso()
            if not degree and not inst:
                continue
            conf = 0.4 + (0.25 if degree else 0) + (0.25 if inst else 0) + (0.1 if end else 0)
            out.append(EducationEntry(
                degree=degree, degree_level=level or "unknown", field_of_study=field, institution=inst,
                start=start, end=end, grade=grade, confidence=round(min(1.0, conf), 2),
                evidence=[c.ev(g[0], g[-1], section="education")],
            ))
            c.used.update(g)
    return out


def _projects(c: _Ctx) -> List[ProjectEntry]:
    out: List[ProjectEntry] = []
    for idx in c.section_lines("projects"):
        blocks: List[List[int]] = []
        cur: List[int] = []
        for i in idx:
            t = c.texts[i]
            if cur and _is_header_like(t) and len(t) <= 80 and not _DESC_LABEL.match(t):
                blocks.append(cur)
                cur = []
            cur.append(i)
        if cur:
            blocks.append(cur)
        for blk in blocks:
            head = strip_bullet(c.texts[blk[0]])
            name = _strip_dates(re.split(r"\s*[|:]\s*|\s+[–—-]\s+", head)[0]) or head
            desc = [strip_bullet(c.texts[i]) for i in blk[1:]]
            if not desc and ":" in head:
                desc = [head.split(":", 1)[1].strip()]
            out.append(ProjectEntry(
                name=name[:120], description=desc, skills_mentioned=_mentions_in(c, blk),
                confidence=0.8 if desc else 0.6, evidence=[c.ev(blk[0], blk[-1], section="projects")],
            ))
            c.used.update(blk)
    return out


def _certifications(c: _Ctx) -> List[CertificationEntry]:
    out: List[CertificationEntry] = []
    for idx in c.section_lines("certifications"):
        for i in idx:
            t = strip_bullet(c.texts[i])
            if len(t) < 3:
                continue
            if out and t[0].islower() and out[-1].evidence and out[-1].evidence[0].line_end == i - 1:
                continue  # continuation line
            cm = CRED_RE.search(t)
            cred = cm.group(1) if cm else None
            body = CRED_RE.sub("", t)
            sd = dates.find_single_dates(body)
            date = sd[-1][0].iso() if sd else None
            name = body
            for _, (a, b) in sorted(sd, key=lambda x: -x[1][0]):
                name = name[:a] + name[b:]
            # "Name - Level, Issuer, Date | ID": the name is the first comma part; a dash tail is kept when it is a
            # level ("- Associate"), otherwise it is the issuer
            head = re.split(r"\s*\|\s*|\s*\(\s*", name)[0]
            segs = [x.strip(" ,.-()") for x in head.split(",")]
            name = segs[0] or t
            rest_segs = [x for x in segs[1:] if x]
            dm = re.search(r"\s+[–—-]\s+", name)
            if dm and not _CERT_LEVEL.match(name[dm.end():]):
                rest_segs.insert(0, name[dm.end():].strip())
                name = name[:dm.start()].strip()
            by = re.search(r"\s+(?:by|from)\s+", name)
            if by:
                rest_segs.insert(0, name[by.end():].strip())
                name = name[:by.start()].strip()
            # the issuer must be stated next to the name, not inferred from a vendor word inside the name
            # ("AWS Certified Developer" alone does not say who issued it)
            rest = " , ".join(rest_segs)
            issuer = None
            for disp, rx in ISSUERS:
                if re.search(rx, rest):
                    issuer = disp
                    break
            if issuer is None:
                stated = next((x for x in rest_segs if re.search(r"[A-Za-z]{3,}", x) and not dates.find_single_dates(x)), None)
                issuer = stated[:120] if stated else None
            out.append(CertificationEntry(
                name=name[:160], issuer=issuer, date=date, credential_id=cred,
                is_complete=bool(issuer or date), confidence=0.85 if (issuer or date) else 0.6,
                evidence=[c.ev(i, section="certifications")],
            ))
            c.used.add(i)
    return out


def _skill_terms(line: str) -> List[str]:
    t = strip_bullet(line)
    if re.match(r"^[A-Za-z][A-Za-z &/\-]{1,40}:\s*\S", t):
        t = t.split(":", 1)[1]
    t = re.sub(r"[()\[\]]", ",", t)
    terms = []
    for p in re.split(r"\s*[,|;•·●▪]\s*", t):
        p = p.strip(" .-:")
        if p:
            terms.append(p)
    return terms


def _skills(c: _Ctx) -> List[SkillMention]:
    tax = get_taxonomy()
    agg: Dict[str, SkillMention] = {}

    def add(sid: str, surface: str, ctx: str, i: int, sec: Optional[str], in_tax: bool = True) -> None:
        e = tax.get(sid)
        sm = agg.get(sid)
        if sm is None:
            sm = SkillMention(skill_id=sid, name=tax.name(sid), category=e.category if e else None, in_taxonomy=in_tax)
            agg[sid] = sm
        if surface not in sm.raw:
            sm.raw.append(surface)
        if ctx not in sm.contexts:
            sm.contexts.append(ctx)
        if len(sm.evidence) < 5 and all(ev.line_start != i for ev in sm.evidence):
            sm.evidence.append(c.ev(i, section=sec))

    for idx in c.section_lines("skills"):
        for i in idx:
            c.used.add(i)
            for term in _skill_terms(c.texts[i]):
                sid = tax.canonicalize(term)
                if sid:
                    add(sid, term, "skills_section", i, "skills")
                    continue
                subs = [s.strip() for s in term.split("/")] if "/" in term else []
                sub_ids = [(s, tax.canonicalize(s)) for s in subs if s]
                if sub_ids and all(x for _, x in sub_ids):
                    for s, x in sub_ids:
                        add(x, s, "skills_section", i, "skills")  # type: ignore[arg-type]
                    continue
                ms = tax.find_mentions(term, allow_case_sensitive=True)
                if ms:
                    for m in ms:
                        add(m.skill_id, m.surface, "skills_section", i, "skills")
                    continue
                if 1 <= len(term.split()) <= 4 and 1 < len(term) <= 40 and not re.fullmatch(r"[\d\W]+", term):
                    add("raw:" + normalize(term), term, "skills_section", i, "skills", in_tax=False)

    for sec_name, ctx in list(SKILL_CONTEXT.items()) + [("header", "other"), ("other", "other")]:
        for idx in c.section_lines(sec_name):
            for i in idx:
                t = c.texts[i]
                if sec_name == "header" and (EMAIL_RE.search(t) or LINK_RE.search(t)):
                    continue
                cs_ok = "," in t or "|" in t
                for m in tax.find_mentions(t, allow_case_sensitive=cs_ok):
                    add(m.skill_id, m.surface, ctx, i, sec_name)
    for sm in agg.values():
        sm.evidence = dedupe_evidence(sm.evidence, limit=5)
    return list(agg.values())


def extract_profile(doc: SourceDocument, candidate_id: str) -> CandidateProfile:
    c = _Ctx(doc)
    warnings: List[str] = []
    if c.protected:
        warnings.append(f"protected attribute lines ignored ({len(c.protected)})")
    if c.injection:
        warnings.append(f"possible prompt-injection text ignored for extraction ({len(c.injection)} line(s))")
    contact = _contact(c)

    summary = None
    for idx in c.section_lines("summary"):
        summary = " ".join(c.texts[i] for i in idx)[:1500]
        c.used.update(idx)
        break

    exp_groups = c.section_lines("experience")
    if exp_groups:
        experience, intervals = _experience(c, exp_groups)
    else:
        loose = [i for i in range(len(c.texts)) if c.sec_of.get(i) in ("header", "other", None)
                 and i not in c.protected and i not in c.used and i not in c.headings and i not in c.injection]
        experience, intervals = _experience(c, [loose], require_dates=True) if loose else ([], [])
        warnings.append("no experience section found" + (f"; {len(experience)} dated role(s) recovered" if experience else ""))
    education = _education(c)
    projects = _projects(c)
    certifications = _certifications(c)
    skills = _skills(c)

    undated = sum(1 for e in experience if "missing_dates" in e.flags)
    if undated:
        warnings.append(f"{undated} role(s) without dates; excluded from total experience")
    if any("year_precision" in e.flags for e in experience):
        warnings.append("some roles have year-only dates; durations are approximate")
    if not education:
        warnings.append("no education entries extracted")
    if not contact.name:
        warnings.append("candidate name not found")
    total = dates.merge_months(intervals) if intervals else None

    def mean(xs: List[float]) -> float:
        return round(sum(xs) / len(xs), 2) if xs else 0.0

    has_skills_sec = bool(c.section_lines("skills"))
    fc = {
        "name": contact.name.confidence if contact.name else 0.0,
        "email": contact.email.confidence if contact.email else 0.0,
        "phone": contact.phone.confidence if contact.phone else 0.0,
        "experience": mean([e.confidence for e in experience]),
        "education": mean([e.confidence for e in education]),
        "skills": (0.9 if has_skills_sec and len(skills) >= 3 else 0.6 if skills else 0.0),
    }
    contact_lines = {ev.line_start for fv in [contact.name, contact.email, contact.phone, contact.location, *contact.links]
                     if fv for ev in fv.evidence}
    content = [i for i in range(len(c.texts)) if i not in c.protected and i not in c.headings]
    assigned = {i for i in content if c.sec_of.get(i) not in (None, "header", "other")} | contact_lines
    ratio = round(1 - len([i for i in content if i in assigned]) / len(content), 3) if content else 0.0

    report = ExtractionReport(
        method=ExtractionMethod.RULES, field_confidence=fc, warnings=warnings,
        unassigned_line_ratio=min(1.0, max(0.0, ratio)), text_chars=len(doc.text),
    )
    return CandidateProfile(
        candidate_id=candidate_id, document_id=doc.document_id, file_name=doc.file_name, contact=contact,
        summary=summary, sections=c.sections, education=education, experience=experience, projects=projects,
        certifications=certifications, skills=skills, total_experience_months=total, extraction=report,
    )
