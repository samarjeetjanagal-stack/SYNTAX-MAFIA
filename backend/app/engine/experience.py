"""Experience & qualification assessment (Agent D logic, pure and deterministic).

Judges how relevant each role is to the job, how many relevant months the
candidate has, and checks experience / education / certification requirements.
Every check cites the resume lines it relied on.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Set, Tuple

from rapidfuzz import fuzz

from ..schemas.common import Evidence
from ..schemas.evaluation import ExperienceAssessment, RequirementCheck, RoleAssessment
from ..schemas.job import JobProfile, Requirement
from ..schemas.resume import ExperienceEntry, ResumeAnalysis
from .dates import DateRange, merge_months, parse_date_token, reference_date
from .taxonomy import get_taxonomy
from .text import dedupe_evidence, make_evidence, normalize, tokens

RELEVANCE_THRESHOLD = 0.35
DEGREE_RANK = {
    "doctorate": 6,
    "masters": 5,
    "bachelors": 4,
    "associate": 3,
    "diploma": 2,
    "high_school": 1,
    "certificate": 1,
}
_PRESENT = {"present", "current", "currently", "now", "ongoing", "today", "till date", "to date"}
# software-development role family: a role with such a title is professional software experience even when its
# bullets name no specific technology (e.g. "Software Engineer - developed internal web applications")
_DEV_TITLE = re.compile(
    r"\b(software|developer|programmer|coder|devops|sre|site reliability|full[- ]?stack|back[- ]?end|front[- ]?end)\b|"
    r"\b(?:software|backend|back-end|frontend|front-end|platform|cloud|data|ml|machine learning|ai|devops|infrastructure|"
    r"systems|application|security|qa|test|mobile|ios|android|python|java|solutions|web|integration|api)\s+"
    r"(?:engineer|architect|engineering)\b",
    re.IGNORECASE)
_NON_PRO_TITLE = re.compile(r"\b(student|bootcamp|learner|volunteer)\b", re.IGNORECASE)
# "X or a similar/equivalent ... certification" in the certification's own clause
_SIMILAR_OK = re.compile(r"\bor\s+(?:an?\s+)?(?:similar|equivalent|comparable)\b[^;.]{0,40}?\bcertifi", re.IGNORECASE)
_CLOUD_CERT_FAMILY = {"aws", "amazon", "azure", "gcp", "kubernetes", "cka", "ckad", "cks"}
_CERT_LEVELS = {"fundamentals": 0, "practitioner": 0, "foundation": 0, "associate": 1, "professional": 2,
                "expert": 3, "specialty": 3}
_CERT_ROLES = {"architect", "developer", "engineer", "administrator", "sysops", "data", "security", "network",
               "devops", "analyst", "specialist", "consultant", "machine", "database", "networking"}
_CERT_ALIASES = [  # exam codes / abbreviations -> full names (appended to the candidate text before matching)
    (r"\bsaa(?:-c0\d)?\b", "aws certified solutions architect associate"),
    (r"\bsap(?:-c0\d)\b", "aws certified solutions architect professional"),
    (r"\bclf(?:-c0\d)?\b", "aws certified cloud practitioner"),
    (r"\bdva(?:-c0\d)?\b", "aws certified developer associate"),
    (r"\bsoa(?:-c0\d)?\b", "aws certified sysops administrator associate"),
    (r"\baz-900\b", "microsoft azure fundamentals"),
    (r"\baz-104\b", "microsoft azure administrator associate"),
    (r"\baz-204\b", "microsoft azure developer associate"),
    (r"\baz-305\b", "microsoft azure solutions architect expert"),
    (r"\bcka\b", "certified kubernetes administrator"),
    (r"\bckad\b", "certified kubernetes application developer"),
]
_NOT_HELD = re.compile(r"\b(preparing|pursuing|studying|in progress|working towards|planned|expected)\b", re.IGNORECASE)
_CERT_CUE = re.compile(r"\b(certifi\w*|certificate|credential)\b", re.IGNORECASE)
_YEARS_CLAIM = re.compile(r"(\d{1,2}(?:\.\d)?)\s*\+\s*(?:years|yrs)", re.IGNORECASE)


# --------------------------------------------------------------------------- dates
def role_range(role: ExperienceEntry) -> Optional[DateRange]:
    """DateRange for a role from its start/end/is_current fields, or None when not parseable."""
    if not role.start:
        return None
    start = parse_date_token(role.start)
    if start is None:
        return None
    end_raw = (role.end or "").strip()
    if role.is_current or normalize(end_raw) in _PRESENT:
        return DateRange(start, None, True, f"{role.start} - present", (0, 0))
    if not end_raw:
        return None
    end = parse_date_token(end_raw)
    if end is None:
        return None
    return DateRange(start, end, False, f"{role.start} - {end_raw}", (0, 0))


def role_interval(role: ExperienceEntry) -> Optional[Tuple[int, int]]:
    dr = role_range(role)
    return dr.interval(reference_date()) if dr else None


def role_intervals(analysis: ResumeAnalysis) -> List[Tuple[int, Tuple[int, int]]]:
    out = []
    for i, r in enumerate(analysis.profile.experience):
        iv = role_interval(r)
        if iv is not None and iv[1] > iv[0]:
            out.append((i, iv))
    return out


# --------------------------------------------------------------------------- job terms
def job_skill_ids(job: JobProfile) -> Set[str]:
    ids: Set[str] = set()
    for r in job.requirements:
        if r.kind == "skill" and r.skill_id:
            ids.add(r.skill_id)
            ids.update(r.alternatives)
    return ids


def _job_terms(job: JobProfile) -> Set[str]:
    return job_skill_ids(job) | {normalize(k) for k in job.domain_keywords if k.strip()}


def _role_skills(role: ExperienceEntry) -> Set[str]:
    tax = get_taxonomy()
    ids = set(role.skills_mentioned)
    text = " ".join([role.title or ""] + list(role.description))
    ids.update(m.skill_id for m in tax.find_mentions(text))
    return ids


def _assess_role(idx: int, role: ExperienceEntry, job: JobProfile, terms: Set[str]) -> RoleAssessment:
    tax = get_taxonomy()
    rskills = _role_skills(role)
    rtext = normalize(" ".join([role.title or ""] + list(role.description)))
    rtokens = set(tokens(rtext))
    matched: List[str] = []
    weight = 0.0
    for t in sorted(terms):
        if t in rskills:
            weight += 1.0
            matched.append(tax.name(t))
            continue
        tt = t.replace("_", " ")
        if tt in rtokens or (" " in tt and re.search(r"(?<![a-z0-9])" + re.escape(tt) + r"(?![a-z0-9])", rtext)):
            weight += 1.0
            matched.append(tax.name(t) if tax.get(t) else t)
            continue
        if tax.get(t) and any(tax.relation(t, s) == "related" for s in rskills):
            weight += 0.5
            matched.append(f"{tax.name(t)} (related)")
    denom = max(1, min(len(terms), 4))
    overlap = min(1.0, weight / denom)
    title_sim = fuzz.token_set_ratio(normalize(role.title or ""), normalize(job.title)) / 100 if role.title else 0.0
    relevance = round(min(1.0, 0.7 * overlap + 0.3 * title_sim), 3)
    dev_family = bool(
        role.title and _DEV_TITLE.search(role.title) and not _NON_PRO_TITLE.search(role.title)
        and _DEV_TITLE.search(job.title or "")
    )
    if dev_family and relevance < RELEVANCE_THRESHOLD:
        relevance = RELEVANCE_THRESHOLD
    relevant = relevance >= RELEVANCE_THRESHOLD
    parts = [f"relevance {relevance:.2f}"]
    if dev_family:
        parts.append("software-development role title counts as professional development experience")
    parts.append(f"matched terms: {', '.join(matched)}" if matched else "no job skills or keywords found in this role")
    parts.append(f"title similarity {title_sim:.2f}")
    return RoleAssessment(
        index=idx,
        title=role.title,
        company=role.company,
        duration_months=role.duration_months,
        relevance=relevance,
        relevant=relevant,
        matched_terms=matched,
        rationale="; ".join(parts) + (" (relevant)" if relevant else " (below 0.35 threshold)"),
        evidence=list(role.evidence),
    )


# --------------------------------------------------------------------------- checks
def _experience_requirement(job: JobProfile) -> Optional[Requirement]:
    req = job.by_id("exp:total")
    if req is not None and req.min_years:
        return req
    return next((r for r in job.requirements if r.kind == "experience" and r.min_years), None)


def _edu_check(req: Requirement, analysis: ResumeAnalysis) -> RequirementCheck:
    entries = analysis.profile.education
    need = DEGREE_RANK.get(req.degree_level or "", 0)
    fields = [normalize(f) for f in req.fields_of_study if f.strip()]
    allows_related = any("related" in f for f in fields)
    named_fields = [re.sub(r"\b(or )?(a )?related( field| fields| discipline)?\b", "", f).strip(" ,/") for f in fields]
    named_fields = [f for f in named_fields if f]

    best: Tuple[float, str, str, List[Evidence]] = (0.0, "unknown", "", [])
    known_any = False
    for e in entries:
        rank = DEGREE_RANK.get(e.degree_level or "", 0)
        if rank == 0:
            continue
        known_any = True
        label = e.degree or e.degree_level or "degree"
        field = normalize(e.field_of_study or "")
        field_ok: Optional[bool]
        if not named_fields:
            field_ok = True
        elif not field:
            field_ok = None
        else:
            field_ok = any(fuzz.partial_ratio(field, f) >= 80 for f in named_fields)
        if rank >= need:
            if field_ok:
                cand = (1.0, "met", f"{label}{' in ' + e.field_of_study if e.field_of_study else ''} meets {req.label}")
            else:
                why = "field not stated" if field_ok is None else (
                    "field differs, related fields accepted" if allows_related else "field differs from requested"
                )
                cand = (0.75, "partially_met", f"{label} meets the level; {why} ({req.label})")
        elif rank == need - 1:
            cand = (0.4, "partially_met", f"{label} is one level below {req.degree_level} ({req.label})")
        else:
            cand = (0.0, "not_met", f"{label} is below {req.degree_level} ({req.label})")
        if cand[0] > best[0] or (best[1] == "unknown"):
            best = (cand[0], cand[1], cand[2], list(e.evidence))
    if not known_any:
        status = "unknown" if entries else "not_met"
        detail = (
            f"education listed but degree level unclear vs {req.label}"
            if entries
            else f"no education entry found vs {req.label}"
        )
        ev = [x for e in entries for x in e.evidence]
        return RequirementCheck(
            requirement_id=req.requirement_id, label=req.label, priority=req.priority,
            status=status, detail=detail, score=0.0, evidence=dedupe_evidence(ev),
        )
    return RequirementCheck(
        requirement_id=req.requirement_id, label=req.label, priority=req.priority,
        status=best[1], detail=best[2], score=best[0], evidence=dedupe_evidence(best[3]),
    )


_CERT_STOP = {"certification", "certificate", "certified", "certifications", "required", "preferred", "a", "an", "the"}


def _cert_key(s: str) -> str:
    return " ".join(t for t in tokens(s) if t not in _CERT_STOP)


def _expand_aliases(text: str) -> str:
    extra = [full for rx, full in _CERT_ALIASES if re.search(rx, text, re.IGNORECASE)]
    return " ".join([text, *extra])


def _cert_matches(key: str, candidate: str) -> bool:
    """Same certification? token_set_ratio alone scores a bare subset ("AWS") 100 against "AWS Solutions Architect",
    so also require (a) most of the required words, (b) every role word of the requirement (Azure *Administrator* is not
    Azure *Developer*), (c) the candidate's level to be at least the required level (Associate does not meet Professional)."""
    if not candidate:
        return False
    candidate = _expand_aliases(candidate)
    kt, ct = set(tokens(key)), set(tokens(candidate))
    if len(kt & ct) / max(1, len(kt)) < 0.75:
        return False
    if not (kt & _CERT_ROLES) <= ct:
        return False
    k_lv = [_CERT_LEVELS[t] for t in kt if t in _CERT_LEVELS]
    c_lv = [_CERT_LEVELS[t] for t in ct if t in _CERT_LEVELS]
    if k_lv and (not c_lv or max(c_lv) < max(k_lv)):
        return False
    return fuzz.token_set_ratio(key, candidate) >= 80


def _cert_clause(req: Requirement) -> str:
    """The clause of the job description that names this certification (not the whole line)."""
    for e in req.evidence:
        for part in re.split(r";|\.\s|\s+[–—]\s+", e.text):
            if normalize(req.label)[:12] in normalize(part):
                return part
    return req.label


def _cert_check(req: Requirement, analysis: ResumeAnalysis) -> RequirementCheck:
    key = _cert_key(req.label) or normalize(req.label)
    for c in analysis.profile.certifications:
        if _cert_matches(key, _cert_key(c.name) or normalize(c.name)):
            return RequirementCheck(
                requirement_id=req.requirement_id, label=req.label, priority=req.priority, status="met",
                detail=f"certification '{c.name}' matches {req.label}", score=1.0, evidence=dedupe_evidence(c.evidence),
            )
    lines = analysis.document.lines
    cert_lines = {i for sec in analysis.profile.sections if sec.name == "certifications"
                  for i in range(sec.line_start, sec.line_end + 1)}
    for ln in lines:
        if _NOT_HELD.search(ln.text) or not (ln.index in cert_lines or _CERT_CUE.search(ln.text)):
            continue
        lk = _cert_key(ln.text)
        if lk and len(lk) >= 3 and _cert_matches(key, lk):
            ev = make_evidence(lines, ln.index, doc_id=analysis.document.document_id)
            return RequirementCheck(
                requirement_id=req.requirement_id, label=req.label, priority=req.priority, status="met",
                detail=f"document line mentions {req.label}", score=1.0, evidence=[ev],
            )
    # "X or a similar cloud certification": a certification from the same vendor / cloud family partially meets it
    clause = _cert_clause(req)
    if _SIMILAR_OK.search(clause):
        family = set(tokens(req.label)) & _CLOUD_CERT_FAMILY
        for c in analysis.profile.certifications:
            shared = family & set(tokens(_expand_aliases(c.name)))
            if shared:
                return RequirementCheck(
                    requirement_id=req.requirement_id, label=req.label, priority=req.priority, status="partially_met",
                    detail=f"'{c.name}' is a similar certification ({', '.join(sorted(shared))}); the job accepts "
                           f"a similar certification to {req.label}",
                    score=0.6, evidence=dedupe_evidence(c.evidence),
                )
    return RequirementCheck(
        requirement_id=req.requirement_id, label=req.label, priority=req.priority, status="not_met",
        detail=f"no certification matching {req.label} found in the resume", score=0.0,
    )


# --------------------------------------------------------------------------- inconsistencies
def _inconsistencies(analysis: ResumeAnalysis, total_months: Optional[int]) -> List[str]:
    out: List[str] = []
    ref = reference_date()
    ref_ord = ref.year * 12 + ref.month - 1
    for i, r in enumerate(analysis.profile.experience):
        name = r.title or r.company or f"role {i + 1}"
        s = parse_date_token(r.start) if r.start else None
        e = parse_date_token(r.end) if (r.end and normalize(r.end) not in _PRESENT) else None
        if s and e and e.ordinal(12) < s.ordinal(1):
            out.append(f"{name}: end date {r.end} is before start date {r.start}")
        for lbl, d in (("start", s), ("end", e)):
            if d is None:
                continue
            future = d.year > ref.year if d.month is None else d.ordinal() > ref_ord
            if future:
                out.append(f"{name}: {lbl} date {d.iso()} is after the reference date {ref.isoformat()}")
    ivs = [iv for _, iv in role_intervals(analysis)]
    points = sorted([(s, 1) for s, _ in ivs] + [(e, -1) for _, e in ivs], key=lambda p: (p[0], p[1]))
    cur = peak = 0
    for _, d in points:
        cur += d
        peak = max(peak, cur)
    if peak > 2:
        out.append(f"{peak} roles overlap in time; concurrent positions should be confirmed")
    if analysis.profile.summary and total_months is not None:
        m = _YEARS_CLAIM.search(analysis.profile.summary)
        if m:
            claimed = float(m.group(1)) * 12
            # "N+ years" is a lower bound: only a claim exceeding the dated total by > 24 months conflicts
            if claimed - total_months > 24:
                out.append(
                    f"summary claims {m.group(1)}+ years but dated roles add up to {total_months / 12:.1f} years"
                )
    return out


# --------------------------------------------------------------------------- main
def assess_experience(analysis: ResumeAnalysis, job: JobProfile) -> ExperienceAssessment:
    profile = analysis.profile
    tax = get_taxonomy()
    terms = _job_terms(job)
    roles = [_assess_role(i, r, job, terms) for i, r in enumerate(profile.experience)]

    ivs = dict(role_intervals(analysis))
    all_ivs = list(ivs.values())
    total_months = profile.total_experience_months
    if total_months is None and all_ivs:
        total_months = merge_months(all_ivs)

    relevant_idx = [ra.index for ra in roles if ra.relevant]
    rel_ivs = [ivs[i] for i in relevant_idx if i in ivs]
    relevant_months: Optional[int] = None
    if rel_ivs:
        relevant_months = merge_months(rel_ivs)
    elif relevant_idx:
        durs = [profile.experience[i].duration_months for i in relevant_idx if profile.experience[i].duration_months]
        relevant_months = sum(durs) if durs else None
    elif all_ivs or total_months is not None:
        relevant_months = 0  # durations known, but no role is relevant

    rel_ev = dedupe_evidence([e for i in relevant_idx for e in profile.experience[i].evidence], limit=5)
    checks: List[RequirementCheck] = []
    explanations: Dict[str, str] = {}

    # ---- experience
    exp_req = _experience_requirement(job)
    durations_unknown = relevant_months is None
    if exp_req is not None:
        m = float(exp_req.min_years or 0)
        if durations_unknown:
            exp_score = 0.3 if relevant_idx else 0.0
            checks.append(RequirementCheck(
                requirement_id=exp_req.requirement_id, label=exp_req.label, priority=exp_req.priority,
                status="unknown", score=exp_score, evidence=rel_ev,
                detail=f"role dates missing, relevant years cannot be computed vs {m:g} required",
            ))
            explanations["experience"] = (
                f"Score {exp_score:.2f}: {len(relevant_idx)} relevant role(s) but durations are unknown, "
                f"so years cannot be compared with the {m:g} required."
            )
        else:
            ry = (relevant_months or 0) / 12
            ty = (total_months or 0) / 12
            exp_score = round(0.7 * min(1.0, ry / m) + 0.3 * min(1.0, ty / m), 4) if m > 0 else 1.0
            status = "met" if ry >= m else ("partially_met" if ry >= 0.5 * m else "not_met")
            checks.append(RequirementCheck(
                requirement_id=exp_req.requirement_id, label=exp_req.label, priority=exp_req.priority,
                status=status, score=min(1.0, ry / m) if m > 0 else 1.0, evidence=rel_ev,
                detail=f"{ry:.1f} relevant years vs {m:g} required",
            ))
            explanations["experience"] = (
                f"Score {exp_score:.2f}: {ry:.1f} relevant years and {ty:.1f} total years "
                f"against {m:g} required (70% relevant, 30% total)."
            )
    else:
        if durations_unknown:
            exp_score = 0.3 if relevant_idx else 0.0
            explanations["experience"] = (
                f"Score {exp_score:.2f}: no years requirement; {len(relevant_idx)} relevant role(s) with unknown durations."
            )
        else:
            exp_score = round(min(1.0, (relevant_months or 0) / 36), 4)
            explanations["experience"] = (
                f"Score {exp_score:.2f}: no years requirement; {(relevant_months or 0) / 12:.1f} relevant years "
                f"measured against a 3-year reference."
            )

    # ---- education
    edu_reqs = [r for r in job.requirements if r.kind == "education"]
    if edu_reqs:
        edu_checks = [_edu_check(r, analysis) for r in edu_reqs]
        checks.extend(edu_checks)
        edu_score = round(sum(c.score for c in edu_checks) / len(edu_checks), 4)
        explanations["education"] = f"Score {edu_score:.2f}: " + "; ".join(c.detail for c in edu_checks) + "."
    else:
        has_degree = any(DEGREE_RANK.get(e.degree_level or "", 0) > 0 or e.degree for e in profile.education)
        edu_score = 1.0 if has_degree else 0.5
        explanations["education"] = (
            f"Score {edu_score:.2f}: the job states no education requirement; "
            + (f"{len(profile.education)} education entr{'y' if len(profile.education) == 1 else 'ies'} listed."
               if has_degree else "no degree listed, scored neutral.")
        )

    # ---- certifications & projects
    cert_reqs = [r for r in job.requirements if r.kind == "certification"]
    cert_checks = [_cert_check(r, analysis) for r in cert_reqs]
    checks.extend(cert_checks)
    jskills = job_skill_ids(job)
    relevant_projects: List[str] = []
    for p in profile.projects:
        pskills = set(p.skills_mentioned) | {m.skill_id for m in tax.find_mentions(" ".join([p.name] + p.description))}
        if pskills & jskills:
            relevant_projects.append(p.name)
    proj_part = min(1.0, len(relevant_projects) / 2)
    if cert_reqs:
        met = sum(1 for c in cert_checks if c.status == "met")
        cert_part = met / len(cert_reqs)
        cert_txt = f"{met}/{len(cert_reqs)} required certifications found"
    elif profile.certifications:
        rel_certs = [c for c in profile.certifications if {m.skill_id for m in tax.find_mentions(c.name)} & jskills]
        cert_part = min(1.0, len(rel_certs) / 1)
        cert_txt = f"{len(rel_certs)} of {len(profile.certifications)} certifications relate to job skills"
    else:
        cert_part = 0.5
        cert_txt = "no certifications listed and none required (neutral)"
    pc_score = round(0.6 * proj_part + 0.4 * cert_part, 4)
    explanations["projects_certs"] = (
        f"Score {pc_score:.2f}: {len(relevant_projects)} relevant project(s) of {len(profile.projects)}; {cert_txt}."
    )

    return ExperienceAssessment(
        candidate_id=profile.candidate_id,
        job_version=job.version,
        total_months=total_months,
        relevant_months=relevant_months,
        roles=roles,
        requirement_checks=checks,
        experience_score=max(0.0, min(1.0, exp_score)),
        education_score=max(0.0, min(1.0, edu_score)),
        projects_certs_score=max(0.0, min(1.0, pc_score)),
        relevant_projects=relevant_projects,
        inconsistencies=_inconsistencies(analysis, total_months),
        explanations=explanations,
    )
