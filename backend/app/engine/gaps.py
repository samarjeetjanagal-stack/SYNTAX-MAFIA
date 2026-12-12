"""Information gap detection (Agent E logic, pure and deterministic).

A gap is never proof of incompetence. Each gap says whether the information is
`absent` (a text search confirms it is not in the resume), `not_extracted`
(the text contains it but the extractor missed it) or `ambiguous` (present but
insufficiently supported).
"""
from __future__ import annotations

import re
from typing import List, Optional

from ..schemas.common import Evidence, Priority, Severity
from ..schemas.evaluation import ExperienceAssessment, Gap, GapReport, QAReport, SkillMatchResult
from ..schemas.job import JobProfile
from ..schemas.resume import ResumeAnalysis
from .dates import gaps_between, ordinal_to_iso
from .experience import role_range, role_intervals
from .taxonomy import get_taxonomy
from .text import dedupe_evidence, find_in_lines, make_evidence

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s().\-]{8,}\d)")
UNASSIGNED_LIMIT = 0.35
AMBIGUOUS_CAP = 5


def _skill_lines(analysis: ResumeAnalysis, skill_ids: List[str]) -> List[int]:
    """Indices of document lines that mention any of `skill_ids` (taxonomy + case-sensitive hits)."""
    tax = get_taxonomy()
    wanted = set(skill_ids)
    hits: List[int] = []
    for ln in analysis.document.lines:
        if any(m.skill_id in wanted for m in tax.find_mentions(ln.text)):
            hits.append(ln.index)
    for sid in skill_ids:  # skills outside the taxonomy: plain word-bounded search on the name
        if tax.get(sid) is None:
            hits.extend(analysis.document.lines[i].index for i in find_in_lines(analysis.document.lines, tax.name(sid)))
    return sorted(set(hits))


def _line_ev(analysis: ResumeAnalysis, idx: int) -> Evidence:
    return make_evidence(analysis.document.lines, idx, doc_id=analysis.document.document_id)


def detect_gaps(
    analysis: ResumeAnalysis,
    job: JobProfile,
    skills: SkillMatchResult,
    experience: ExperienceAssessment,
    extraction_qa: Optional[QAReport] = None,
) -> GapReport:
    profile = analysis.profile
    tax = get_taxonomy()
    gaps: List[Gap] = []

    def add(category, status, severity, message, *, rid=None, key=None, review=False, evidence=None):
        gid = f"{category}:{rid if rid is not None else key if key is not None else len(gaps)}"
        if any(g.gap_id == gid for g in gaps):
            gid = f"{gid}:{len(gaps)}"
        gaps.append(Gap(
            gap_id=gid, category=category, status=status, severity=severity, requirement_id=rid,
            message=message, needs_human_review=review or status == "not_extracted",
            evidence=dedupe_evidence(evidence or []),
        ))

    # ---- skills
    for m in skills.matches:
        mandatory = m.priority == Priority.MANDATORY
        req = job.by_id(m.requirement_id)
        if m.match_type == "missing":
            ids = [req.skill_id] + list(req.alternatives) if req and req.skill_id else []
            found = _skill_lines(analysis, ids) if ids else []
            cat = "missing_mandatory" if mandatory else "missing_preferred"
            sev = Severity.CRITICAL if mandatory else Severity.WARNING
            kind = "mandatory" if mandatory else "preferred"
            if found:
                add(cat, "not_extracted", sev,
                    f"{m.requirement_label} ({kind}) was not matched, but the resume text mentions it on "
                    f"{len(found)} line(s); a reviewer should confirm it before the candidate is penalised.",
                    rid=m.requirement_id, review=True, evidence=[_line_ev(analysis, i) for i in found])
            else:
                add(cat, "absent", sev,
                    f"{m.requirement_label} ({kind}) is not mentioned anywhere in the resume; "
                    + ("a mandatory requirement is unconfirmed." if mandatory else "the preferred-skills score is lower."),
                    rid=m.requirement_id)
        elif m.match_type in ("related", "transferable"):
            # the required skill itself is absent; partial credit comes from a neighbouring skill
            ids = [req.skill_id] + list(req.alternatives) if req and req.skill_id else []
            found = _skill_lines(analysis, ids) if ids else []
            cat = "missing_mandatory" if mandatory else "missing_preferred"
            kind = "mandatory" if mandatory else "preferred"
            add(cat, "not_extracted" if found else "absent", Severity.WARNING if mandatory else Severity.INFO,
                f"{m.requirement_label} ({kind}) is not mentioned in the resume; {m.match_type} skill "
                f"{m.matched_skill_name or m.matched_skill_id} earns partial credit ({m.score:.2f}) instead.",
                rid=m.requirement_id, review=bool(found),
                evidence=([_line_ev(analysis, i) for i in found] if found else m.evidence))
        elif mandatory and m.evidence_strength == "claimed":
            add("unverifiable_claim", "ambiguous", Severity.WARNING,
                f"{m.requirement_label} (mandatory) is listed in skills but not demonstrated in any role or project; "
                "it only earns partial credit until verified.",
                rid=m.requirement_id, evidence=m.evidence)

    # ---- experience / education / certification requirement checks
    for c in experience.requirement_checks:
        mandatory = c.priority == Priority.MANDATORY
        if c.status == "partially_met" and c.requirement_id.startswith("exp:"):
            # some relevant experience, but fewer years than required: a shortfall, not a hard miss
            add("missing_mandatory" if mandatory else "missing_preferred", "absent", Severity.WARNING,
                f"{c.label}: only partially met ({c.detail}); the candidate is below the required experience.",
                rid=c.requirement_id, evidence=c.evidence)
            continue
        if c.status not in ("not_met", "unknown"):
            continue
        cat = "missing_mandatory" if mandatory else "missing_preferred"
        status = "absent" if c.status == "not_met" else "ambiguous"
        sev = Severity.CRITICAL if (mandatory and c.status == "not_met") else Severity.WARNING
        why = "a mandatory requirement is unconfirmed" if mandatory else "it lowers the preferred criteria"
        add(cat, status, sev,
            f"{c.label}: {'not met' if c.status == 'not_met' else 'cannot be verified'} ({c.detail}); {why}.",
            rid=c.requirement_id, evidence=c.evidence)

    # ---- roles
    for i, r in enumerate(profile.experience):
        missing = [f for f, v in (("company", r.company), ("job title", r.title)) if not v]
        name = r.title or r.company or f"role {i + 1}"
        if missing:
            add("incomplete_employment", "absent", Severity.WARNING,
                f"{name}: {' and '.join(missing)} not stated; the role cannot be verified or weighed for relevance.",
                key=i, evidence=r.evidence)
        dr = role_range(r)
        if dr is None and r.duration_months is None:
            add("unspecified_duration", "absent", Severity.WARNING,
                f"{name}: no employment dates given; its duration cannot count toward years of experience.",
                key=i, evidence=r.evidence)
        elif dr is not None and dr.year_precision:
            add("unspecified_duration", "ambiguous", Severity.INFO,
                f"{name}: dates are year-only ({dr.raw}); duration is approximate (could differ by up to 11 months).",
                key=i, evidence=r.evidence)

    # ---- certifications
    for i, c in enumerate(profile.certifications):
        if not c.is_complete:
            add("missing_certification_details", "absent", Severity.INFO,
                f"Certification '{c.name}' has no issuer or date; it cannot be verified as stated.",
                key=i, evidence=c.evidence)

    # ---- ambiguous / unknown skills
    n_amb = 0
    for s in profile.skills:
        if n_amb >= AMBIGUOUS_CAP:
            break
        entry = tax.get(s.skill_id)
        if entry is not None and entry.ambiguous:
            msg = f"Skill '{s.name}' is a loosely used term; what it covers should be confirmed."
        elif not s.in_taxonomy and "skills_section" in s.contexts:
            msg = f"Skill '{s.name}' is not in the skill taxonomy, so it could not be matched against the job."
        else:
            continue
        n_amb += 1
        add("ambiguous_skill", "ambiguous", Severity.INFO, msg, key=s.skill_id, evidence=s.evidence)

    # ---- contact
    for field, rx in (("email", _EMAIL_RE), ("phone", _PHONE_RE)):
        if getattr(profile.contact, field) is not None:
            continue
        hit = next((ln.index for ln in analysis.document.lines if rx.search(ln.text)), None)
        if hit is not None:
            add("missing_contact", "not_extracted", Severity.WARNING,
                f"An {field}-like value appears in the text but was not extracted; the contact record is incomplete.",
                key=field, review=True, evidence=[_line_ev(analysis, hit)])
        else:
            add("missing_contact", "absent", Severity.WARNING,
                f"No {field} found in the resume; the recruiter has fewer ways to contact the candidate.", key=field)

    # ---- extraction quality
    reasons = []
    qa_failed = False
    if extraction_qa is not None:
        failed = [c for c in extraction_qa.checks if not c.passed and c.severity == Severity.CRITICAL]
        if failed:
            qa_failed = True
            reasons.append("extraction QA failed: " + "; ".join(f"{c.name} ({c.detail})" for c in failed[:3]))
    ratio = profile.extraction.unassigned_line_ratio
    if ratio > UNASSIGNED_LIMIT:
        reasons.append(f"{ratio:.0%} of lines are outside any recognised section (limit {UNASSIGNED_LIMIT:.0%})")
    if not profile.sections:
        reasons.append("no resume sections were recognised")
    if reasons:
        add("extraction_failure", "not_extracted", Severity.CRITICAL if qa_failed else Severity.WARNING,
            "Parts of the resume may not have been read correctly: " + "; ".join(reasons)
            + ". Scores may understate the candidate.", key=0, review=True)

    # ---- employment gaps
    ivs = [iv for _, iv in role_intervals(analysis)]
    for k, (s, e) in enumerate(gaps_between(ivs, 6)):
        add("employment_gap", "absent", Severity.INFO,
            f"No role is listed from {ordinal_to_iso(s)} to {ordinal_to_iso(e - 1)} ({e - s} months); "
            "this is a factual timeline gap worth clarifying, not a judgment.", key=k)

    # ---- inconsistencies
    for k, msg in enumerate(experience.inconsistencies):
        add("inconsistency", "ambiguous", Severity.WARNING,
            f"Inconsistent dates or claims: {msg}; the timeline should be confirmed with the candidate.", key=k)

    return GapReport(candidate_id=profile.candidate_id, job_version=job.version, gaps=gaps)
