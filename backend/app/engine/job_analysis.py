"""Job description analysis (Agent B core): rules first, LLM as a verified assistant.

Every extracted requirement carries Evidence pointing at the JD line it came from.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..schemas.common import Evidence, ExtractionMethod, Priority
from ..schemas.job import JobInput, JobProfile, Requirement
from .taxonomy import Mention, get_taxonomy
from .text import clean_line, find_in_lines, is_bullet, make_evidence, normalize, strip_bullet

log = logging.getLogger("ascend.job_analysis")

# ----------------------------------------------------------------- section cues
_MAND_HEAD = re.compile(
    r"\b(requirements?|required|must[\s-]haves?|qualifications?|what you need|what you'll need|what you will need|minimum|who you are|skills)\b",
    re.I,
)
_PREF_HEAD = re.compile(
    r"\b(nice[\s-]to[\s-]haves?|preferred|bonus|plus|good[\s-]to[\s-]haves?|desirable|desired|additional)\b", re.I
)
_RESP_HEAD = re.compile(
    r"\b(responsibilities|what you will do|what you'll do|duties|the role|your role|role|day to day|key tasks)\b", re.I
)
_OTHER_HEAD = re.compile(
    r"\b(about us|about the company|who we are|benefits|perks|what we offer|compensation|salary|how to apply|equal opportunity)\b",
    re.I,
)
# line-level cues
_MAND_LINE = re.compile(r"\b(must|required|requires?|mandatory|essential|strong)\b", re.I)
_PREF_LINE = re.compile(
    r"\b(preferred|prefer|nice[\s-]to[\s-]have|plus|bonus|familiarity|exposure|ideally|good[\s-]to[\s-]have|desirable|advantage)\b",
    re.I,
)

_NUM_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_N = r"(\d+(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten)"
_YRS = r"\s*\+?\s*(?:years?|yrs?)"
_EXP_PATTERNS = [
    re.compile(_N + r"\s*(?:-|–|—|to)\s*" + _N + _YRS, re.I),
    re.compile(r"(?:at\s+least|minimum(?:\s+of)?|min\.?|over|more\s+than)\s*" + _N + _YRS, re.I),
    re.compile(_N + r"\s*\+" + r"\s*(?:years?|yrs?)", re.I),
    re.compile(_N + r"\s*(?:or\s+more|or\s+above|plus)\s*(?:years?|yrs?)", re.I),
    re.compile(_N + _YRS + r"(?:'|’)?\s*(?:of\s+)?(?:[\w/+#.-]+\s+){0,4}?(?:experience|exp\b)", re.I),
]

_DEGREE_WORDS = re.compile(
    r"\b(bachelor'?s?|master'?s?|ph\.?\s?d\.?|doctorate|doctoral|degree|undergraduate|graduate degree|post[\s-]?graduate)\b",
    re.I,
)
_DEGREE_SHORT = re.compile(r"(?<![A-Za-z])(B\.?S\.?c?|M\.?S\.?c?|B\.?Tech|M\.?Tech|B\.?E\.?|M\.?E\.?|MBA|MCA|BCA|B\.?A\.?|M\.?A\.?)(?![A-Za-z])")
_LEVEL_ORDER = ["diploma", "associate", "bachelors", "masters", "doctorate"]

_CERT_ACRONYMS = re.compile(
    r"(?<![A-Za-z])(PMP|CSM|CSPO|CKA|CKAD|CKS|CISSP|CISA|CISM|CEH|CCNA|CCNP|CCIE|CPA|CFA|ACCA|ITIL|PRINCE2|OSCP|SAFe|TOGAF|Security\+|Network\+|CompTIA A\+)(?![A-Za-z])"
)
_CERT_WORD = re.compile(r"\bcertifi(?:ed|cation|cations)\b", re.I)
# certification wording removed before skill extraction: "CKA certification", "AWS Certified Solutions Architect",
# "or a similar cloud certification" name credentials, not skills; the rest of the clause still yields skills
_CERT_SPAN_RES = [
    re.compile(r"\b(?:or\s+)?(?:an?\s+)?(?:similar|equivalent|comparable|related|other|relevant)\s+(?:[\w/+-]+\s+){0,3}certifi\w*", re.I),
    re.compile(r"(?:\b[A-Z][\w+#.&-]*\s+){1,3}[Cc]ertified(?:\s+[A-Z][\w+#.&-]*){0,5}"),
    re.compile(r"(?:\b[\w+#.&-]+\s+){1,2}certifications?\b", re.I),
]


def _without_cert_phrases(clause: str) -> str:
    out = _CERT_ACRONYMS.sub(" ", clause)
    for rx in _CERT_SPAN_RES:
        out = rx.sub(" ", out)
    return out


_CERT_PHRASE = re.compile(
    r"((?:[A-Z][\w+#.&-]*\s+){0,5}[Cc]ertifi(?:ed|cation)(?:\s+(?:in\s+)?[A-Z][\w+#.&-]*){0,5})"
)

_SENIORITY = [
    ("principal", re.compile(r"\b(principal|staff|distinguished|architect)\b", re.I)),
    ("lead", re.compile(r"\b(lead|head of|manager|tech lead|team lead)\b", re.I)),
    ("senior", re.compile(r"\b(senior|sr\.?)\b", re.I)),
    ("intern", re.compile(r"\b(intern|internship|trainee)\b", re.I)),
    ("junior", re.compile(r"\b(junior|jr\.?|entry[\s-]level|graduate|fresher|associate)\b", re.I)),
    ("mid", re.compile(r"\b(mid[\s-]?level|mid|intermediate)\b", re.I)),
]


@dataclass
class _Line:
    index: int
    text: str  # cleaned line, bullet stripped
    section: Optional[str]  # mandatory | preferred | responsibilities | other | None
    heading: bool = False


@dataclass
class _SkillReq:
    primary: str
    alternatives: List[str]
    priority: Priority
    evidence: List[Evidence] = field(default_factory=list)


def _num(s: str) -> float:
    s = s.lower()
    return float(_NUM_WORDS[s]) if s in _NUM_WORDS else float(s)


def _heading_kind(text: str, bullet: bool = False) -> Tuple[Optional[str], str]:
    """Return (section kind, remainder) when `text` looks like a section heading.

    A heading is short and either ends with ':' or carries no sentence punctuation;
    'Requirements: Python, SQL' is a heading with inline content."""
    t = text.strip()
    if not t:
        return None, ""
    head, rest = t, ""
    if ":" in t:
        head, rest = t.split(":", 1)
    elif bullet or len(t.split()) > 6 or t.endswith(".") or _mentions(t):
        return None, ""
    head = head.strip().strip("#*").strip()
    if not head or len(head.split()) > 7:
        return None, ""
    kind = None
    if _OTHER_HEAD.search(head):
        kind = "other"
    elif _PREF_HEAD.search(head):
        kind = "preferred"
    elif _MAND_HEAD.search(head):
        kind = "mandatory"
    elif _RESP_HEAD.search(head):
        kind = "responsibilities"
    return kind, rest.strip()


def _segment(raw_lines: List[str]) -> List[_Line]:
    out: List[_Line] = []
    section: Optional[str] = None
    for i, raw in enumerate(raw_lines):
        cleaned = clean_line(raw)
        text = strip_bullet(cleaned)
        if not text:
            continue
        kind, rest = _heading_kind(text, bullet=is_bullet(cleaned))
        if kind is not None:
            section = kind
            out.append(_Line(i, rest, section, heading=True))
            continue
        out.append(_Line(i, text, section))
    return out


def _clauses(text: str) -> List[str]:
    parts = re.split(r";|\.\s+(?=[A-Z])|\s+[–—]\s+|\(|\)", text)
    return [p.strip() for p in parts if p and p.strip()]


def _list_like(text: str) -> bool:
    segs = [s for s in re.split(r"[,/|;]", text) if s.strip()]
    if len(text.split()) <= 4:
        return True
    if len(segs) >= 2 and sum(len(s.split()) for s in segs) / len(segs) <= 3:
        return True
    return False


def _line_priority(clause: str, section: Optional[str], has_mandatory_section: bool) -> Priority:
    if _PREF_LINE.search(clause):
        return Priority.PREFERRED
    if _MAND_LINE.search(clause):
        return Priority.MANDATORY
    if section == "mandatory":
        return Priority.MANDATORY
    if section == "preferred":
        return Priority.PREFERRED
    # outside requirement sections: mandatory only when the JD has no requirements block at all
    return Priority.PREFERRED if has_mandatory_section else Priority.MANDATORY


def _mentions(clause: str) -> List[Mention]:
    tax = get_taxonomy()
    ms = tax.find_mentions(clause, allow_case_sensitive=_list_like(clause))
    # drop case-sensitive hits overlapping case-insensitive ones; sort by position
    ci = [m for m in ms if not m.case_sensitive_hit]
    cs = [m for m in ms if m.case_sensitive_hit and all(m.end <= c.start or m.start >= c.end for c in ci)]
    return sorted(ci + cs, key=lambda m: m.start)


def _groups(clause: str, ms: List[Mention]) -> List[List[str]]:
    """Group mentions joined by 'or' / '/' into any-of groups ("X, Y or Z" -> one group)."""
    if not ms:
        return []
    low = clause.lower()
    links: List[Optional[str]] = []
    for a, b in zip(ms, ms[1:]):
        gap = re.sub(r"\s+", " ", low[a.end : b.start]).strip()
        if gap in ("/", "or", ", or", "|", "or a", "or an", "either", "/ or"):
            links.append("or")
        elif gap == ",":
            links.append("comma")
        else:
            links.append(None)
    # comma chains count as 'or' only when the chain is closed by an 'or'
    for i in range(len(links) - 1, -1, -1):
        if links[i] == "comma":
            links[i] = "or" if i + 1 < len(links) and links[i + 1] == "or" else None
    groups: List[List[str]] = [[ms[0].skill_id]]
    for link, m in zip(links, ms[1:]):
        if link == "or":
            if m.skill_id not in groups[-1]:
                groups[-1].append(m.skill_id)
        else:
            groups.append([m.skill_id])
    return groups


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", normalize(s)).strip("_")[:40] or "cert"


def _degree_level(clause: str) -> Optional[str]:
    low = clause.lower()
    levels = []
    if re.search(r"ph\.?\s?d|doctor", low):
        levels.append("doctorate")
    if re.search(r"master|graduate degree|post[\s-]?graduate", low) or re.search(
        r"(?<![A-Za-z])(M\.?S\.?c?|M\.?Tech|M\.?E\.|MBA|MCA|M\.?A\.)(?![A-Za-z])", clause
    ):
        levels.append("masters")
    if re.search(r"bachelor|undergraduate", low) or re.search(
        r"(?<![A-Za-z])(B\.?S\.?c?|B\.?Tech|B\.?E\.?|BCA|B\.?A\.)(?![A-Za-z])", clause
    ):
        levels.append("bachelors")
    if re.search(r"\bassociate'?s? degree", low):
        levels.append("associate")
    if re.search(r"\bdiploma\b", low):
        levels.append("diploma")
    if not levels and re.search(r"\bdegree\b", low):
        levels.append("bachelors")
    if not levels:
        return None
    return min(levels, key=_LEVEL_ORDER.index)  # the minimum acceptable level


def _fields(clause: str) -> List[str]:
    m = re.search(r"\b(?:in|of)\s+(.+)$", clause, re.I)
    if not m:
        return []
    tail = re.split(r"\b(?:with|from|and\s+\d|preferred|required|is\s+a|or\s+equivalent\s+experience)\b", m.group(1), flags=re.I)[0]
    parts = re.split(r",|\bor\b|\band\b|/", tail)
    out = []
    for p in parts:
        p = re.sub(r"\b(a|an|the|any|other|similar|relevant|closely|related|field|fields|discipline|equivalent)\b", " ", p, flags=re.I)
        p = re.sub(r"[^\w&+ ]", " ", p)
        p = re.sub(r"\s+", " ", p).strip()
        if p and len(p.split()) <= 5 and not _DEGREE_WORDS.search(p):
            out.append(p)
    return out


def _is_edu(clause: str) -> bool:
    if _DEGREE_WORDS.search(clause):
        return True
    m = _DEGREE_SHORT.search(clause)
    return bool(m and re.search(r"\bdegree\b|\s+in\s+[A-Z]", clause[m.start():]))


def _seniority(title: str, text: str, min_years: Optional[float]) -> Optional[str]:
    for src in (title, text[:600]):
        for label, pat in _SENIORITY:
            if pat.search(src):
                return label  # type: ignore[return-value]
    if min_years is not None:
        return "senior" if min_years >= 5 else "mid" if min_years >= 2 else "junior"
    return None


# ---------------------------------------------------------------- main entry
def analyze_job(job_input: JobInput) -> JobProfile:
    tax = get_taxonomy()
    raw_lines = job_input.description.splitlines() or [job_input.description]
    doc_id = f"job:{job_input.job_id}:v{job_input.version}"
    lines = _segment(raw_lines)
    has_mand = any(l.heading and l.section == "mandatory" for l in lines)
    warnings: List[str] = []

    def ev(idx: int, section: Optional[str]) -> Evidence:
        return make_evidence(raw_lines, idx, doc_id=doc_id, source="job", section=section)

    skill_reqs: Dict[str, _SkillReq] = {}
    exp_req: Optional[Requirement] = None
    edu_req: Optional[Requirement] = None
    certs: Dict[str, Requirement] = {}
    responsibilities: List[str] = []
    domain: List[str] = []

    for ln in lines:
        if not ln.text:
            continue
        # domain keywords from every line (even 'about us')
        for m in _mentions(ln.text):
            if m.skill_id not in domain:
                domain.append(m.skill_id)
        if ln.section == "responsibilities" and not ln.heading:
            responsibilities.append(ln.text)
        if ln.section == "other":
            continue
        for clause in _clauses(ln.text):
            prio = _line_priority(clause, ln.section, has_mand)
            # ---- skills (a certification clause names a credential, not a skill requirement:
            # "AWS Certified Solutions Architect or a similar cloud certification" must not add "cloud computing")
            skill_text = _without_cert_phrases(clause)
            for grp in _groups(skill_text, _mentions(skill_text)) if skill_text.strip() else []:
                key = grp[0]
                existing = skill_reqs.get(key)
                if existing is None:
                    # a skill already listed as an alternative of another group is not duplicated
                    if any(key in r.alternatives for r in skill_reqs.values()) and len(grp) == 1:
                        continue
                    skill_reqs[key] = _SkillReq(key, grp[1:], prio, [ev(ln.index, ln.section)])
                else:
                    if prio == Priority.MANDATORY:
                        existing.priority = Priority.MANDATORY
                    for a in grp[1:]:
                        if a not in existing.alternatives and a != key:
                            existing.alternatives.append(a)
                    if len(existing.evidence) < 3 and all(e.line_start != ln.index for e in existing.evidence):
                        existing.evidence.append(ev(ln.index, ln.section))
            # ---- experience
            for pat in _EXP_PATTERNS:
                m = pat.search(clause)
                if not m:
                    continue
                years = _num(m.group(1))
                if years > 40:
                    break
                req = Requirement(
                    requirement_id="exp:total",
                    kind="experience",
                    label=f"{years:g}+ years of experience",
                    priority=prio,
                    min_years=years,
                    evidence=[ev(ln.index, ln.section)],
                )
                if exp_req is None or (exp_req.priority == Priority.PREFERRED and prio == Priority.MANDATORY):
                    exp_req = req
                break
            # ---- education
            if ln.section != "responsibilities" and _is_edu(clause):
                level = _degree_level(clause)
                if level:
                    fields_ = _fields(clause)
                    label = f"{level.capitalize()} degree" + (f" in {', '.join(fields_)}" if fields_ else "")
                    req = Requirement(
                        requirement_id="edu:degree",
                        kind="education",
                        label=label,
                        priority=prio,
                        degree_level=level,  # type: ignore[arg-type]
                        fields_of_study=fields_,
                        evidence=[ev(ln.index, ln.section)],
                    )
                    if edu_req is None or (edu_req.priority == Priority.PREFERRED and prio == Priority.MANDATORY):
                        edu_req = req
            # ---- certifications
            if ln.section != "responsibilities":
                names: List[str] = [m.group(1) for m in _CERT_ACRONYMS.finditer(clause)]
                if not names and _CERT_WORD.search(clause):
                    m = _CERT_PHRASE.search(clause)
                    phrase = (m.group(1).strip() if m else "") or clause
                    phrase = re.sub(r"\b(is|are|a|an|preferred|required|plus|nice to have)\b", " ", phrase, flags=re.I)
                    phrase = re.sub(r"\s+", " ", phrase).strip(" ,.-")
                    if phrase and phrase.lower() not in ("certification", "certifications", "certified"):
                        names.append(phrase[:80])
                for name in names:
                    rid = f"cert:{_slug(name)}"
                    if rid in certs:
                        if prio == Priority.MANDATORY:
                            certs[rid] = certs[rid].model_copy(update={"priority": prio})
                        continue
                    certs[rid] = Requirement(
                        requirement_id=rid,
                        kind="certification",
                        label=name,
                        priority=prio,
                        evidence=[ev(ln.index, ln.section)],
                    )

    requirements: List[Requirement] = []
    for sr in skill_reqs.values():
        label = " or ".join(tax.name(s) for s in [sr.primary] + sr.alternatives)
        requirements.append(
            Requirement(
                requirement_id=f"skill:{sr.primary}",
                kind="skill",
                label=label,
                priority=sr.priority,
                skill_id=sr.primary,
                alternatives=sr.alternatives,
                evidence=sr.evidence,
            )
        )
    if exp_req:
        requirements.append(exp_req)
    if edu_req:
        requirements.append(edu_req)
    requirements.extend(certs.values())

    for r in requirements:
        for s in [r.skill_id, *r.alternatives]:
            if s and s not in domain:
                domain.append(s)

    if job_input.requirements is not None:
        requirements = [r.model_copy(update={"source": "user"}) for r in job_input.requirements]
        for r in requirements:
            for s in [r.skill_id, *r.alternatives]:
                if s and s not in domain:
                    domain.append(s)
    elif not any(r.kind == "skill" for r in requirements):
        warnings.append("no skill requirements recognised in the job description")

    min_years = next((r.min_years for r in requirements if r.kind == "experience" and r.min_years is not None), None)
    return JobProfile(
        job_id=job_input.job_id,
        version=job_input.version,
        title=job_input.title,
        raw_text=job_input.description,
        requirements=requirements,
        responsibilities=responsibilities,
        domain_keywords=domain,
        seniority=_seniority(job_input.title, job_input.description, min_years),  # type: ignore[arg-type]
        method=ExtractionMethod.RULES,
        warnings=warnings,
    )


# ---------------------------------------------------------------- LLM assist
_LLM_SCHEMA = {
    "type": "object",
    "properties": {
        "skills": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "term": {"type": "string"},
                    "priority": {"type": "string", "enum": ["mandatory", "preferred"]},
                },
                "required": ["term", "priority"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["skills"],
    "additionalProperties": False,
}

_LLM_TASK = (
    "List every technical or professional skill the job description below asks for, copying each skill "
    "term exactly as written, and mark it 'mandatory' when it is required or 'preferred' when it is a "
    "nice-to-have. Already found: {known}. Focus on skills not in that list."
)


async def llm_job_assist(job_input: JobInput, profile: JobProfile, llm) -> JobProfile:
    """Ask the LLM for skills the rules missed; accept only verifiable ones. Never raises."""
    try:
        if llm is None or not getattr(llm, "available", False):
            return profile
        tax = get_taxonomy()
        known = sorted({r.skill_id for r in profile.requirements if r.skill_id})
        data = await llm.extract_json(
            task=_LLM_TASK.format(known=", ".join(known) or "none"),
            document=job_input.description,
            schema=_LLM_SCHEMA,
            max_tokens=1500,
        )
        if not data or not isinstance(data.get("skills"), list):
            return profile
        raw_lines = job_input.description.splitlines() or [job_input.description]
        doc_id = f"job:{job_input.job_id}:v{job_input.version}"
        have = {r.requirement_id for r in profile.requirements}
        covered = {s for r in profile.requirements for s in [r.skill_id, *r.alternatives] if s}
        added: List[Requirement] = []
        rejected: List[str] = []
        for item in data["skills"][:50]:
            if not isinstance(item, dict):
                continue
            term = str(item.get("term", "")).strip()[:80]
            if not term:
                continue
            sid = tax.canonicalize(term)
            idx = find_in_lines(raw_lines, term)
            if not sid or not idx:
                rejected.append(term)
                continue
            if sid in covered or f"skill:{sid}" in have:
                continue
            prio = Priority.MANDATORY if item.get("priority") == "mandatory" else Priority.PREFERRED
            added.append(
                Requirement(
                    requirement_id=f"skill:{sid}",
                    kind="skill",
                    label=tax.name(sid),
                    priority=prio,
                    skill_id=sid,
                    evidence=[make_evidence(raw_lines, idx[0], doc_id=doc_id, source="job")],
                )
            )
            covered.add(sid)
            have.add(f"skill:{sid}")
        if not added and not rejected:
            return profile
        warnings = list(profile.warnings)
        if rejected:
            warnings.append("LLM suggestions rejected (not in taxonomy or not found in the JD): " + ", ".join(rejected[:20]))
        domain = list(profile.domain_keywords) + [r.skill_id for r in added if r.skill_id not in profile.domain_keywords]
        return profile.model_copy(
            update={
                "requirements": list(profile.requirements) + added,
                "domain_keywords": domain,
                "method": ExtractionMethod.HYBRID if added else profile.method,
                "warnings": warnings,
            }
        )
    except Exception as e:  # noqa: BLE001 - assistant must never break the rules path
        log.warning("llm_job_assist failed: %s", e)
        return profile.model_copy(update={"warnings": list(profile.warnings) + [f"LLM job assist failed: {type(e).__name__}"]})
