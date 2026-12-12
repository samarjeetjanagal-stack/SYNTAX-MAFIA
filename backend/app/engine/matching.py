"""Contextual skill matching (Agent C core).

For every skill requirement (and its any-of alternatives) the best candidate
skill wins. Every credited match cites resume evidence; a skill the extractor
missed can still be found by a full-text scan of the document lines.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from rapidfuzz import fuzz

from ..schemas.common import Evidence
from ..schemas.evaluation import ScoringConfig, SkillMatch, SkillMatchResult
from ..schemas.job import JobProfile, Requirement
from ..schemas.resume import ResumeAnalysis, SkillMention
from .taxonomy import Taxonomy, get_taxonomy
from .text import dedupe_evidence, find_in_lines, make_evidence, normalize

_RANK = {"exact": 4, "synonym": 3, "related": 2, "transferable": 1, "missing": 0}
_SECTION_CONTEXT = {
    "experience": "experience",
    "projects": "project",
    "skills": "skills_section",
    "summary": "summary",
    "education": "education",
    "certifications": "certification",
}
FUZZY_THRESHOLD = 90


@dataclass
class _Candidate:
    match_type: str
    skill_id: str
    skill_name: str
    strength: str  # demonstrated | claimed
    similarity: float
    score: float
    evidence: List[Evidence]
    rationale: str


def _strength(contexts: Sequence[str]) -> str:
    return "demonstrated" if any(c in ("experience", "project") for c in contexts) else "claimed"


def _credit(match_type: str, strength: str, config: ScoringConfig) -> float:
    base = {
        "exact": 1.0,
        "synonym": 1.0,
        "related": config.related_skill_credit,
        "transferable": config.transferable_skill_credit,
    }.get(match_type, 0.0)
    if strength == "claimed":
        base *= config.claimed_skill_credit
    return round(min(1.0, max(0.0, base)), 4)


def _section_of(analysis: ResumeAnalysis, line: int) -> Optional[str]:
    for s in analysis.profile.sections:
        if s.line_start <= line <= s.line_end:
            return s.name
    return None


def _mention_evidence(analysis: ResumeAnalysis, s: SkillMention) -> List[Evidence]:
    if s.evidence:
        return list(s.evidence)
    lines = analysis.document.lines
    out: List[Evidence] = []
    for surface in s.raw or [s.name]:
        for i in find_in_lines(lines, surface)[:3]:
            out.append(make_evidence(lines, i, doc_id=analysis.document.document_id, section=_section_of(analysis, i)))
    return dedupe_evidence(out, 3)


def _fuzzy_id(tax: Taxonomy, s: SkillMention, required: str) -> Optional[float]:
    """Similarity (0..1) when an unknown raw skill fuzzily names the required skill."""
    e = tax.get(required)
    if not e:
        return None
    targets = [normalize(e.name)] + [normalize(a) for a in e.aliases]
    best = 0.0
    for surface in s.raw or [s.name]:
        n = normalize(surface)
        for t in targets:
            best = max(best, fuzz.ratio(n, t))
    return best / 100 if best >= FUZZY_THRESHOLD else None


def _from_profile(analysis: ResumeAnalysis, required: str, config: ScoringConfig, tax: Taxonomy) -> Optional[_Candidate]:
    best: Optional[_Candidate] = None
    canon = normalize(tax.name(required))
    for s in analysis.profile.skills:
        unknown = s.skill_id.startswith("raw:") or not s.in_taxonomy or tax.get(s.skill_id) is None
        sim: Optional[float] = None
        if s.skill_id == required:
            surfaces = [normalize(r) for r in (s.raw or [s.name])]
            mtype = "exact" if canon in surfaces else "synonym"
            sim = 1.0
            why = (
                f"'{tax.name(required)}' listed verbatim"
                if mtype == "exact"
                else f"'{', '.join(s.raw or [s.name])}' is an alias of {tax.name(required)}"
            )
        elif unknown:
            sim = _fuzzy_id(tax, s, required)
            if sim is None:
                continue
            mtype = "synonym"
            why = f"'{', '.join(s.raw or [s.name])}' closely matches {tax.name(required)} (fuzzy {sim:.2f})"
        else:
            rel = tax.relation(required, s.skill_id)
            if rel not in ("related", "transferable"):
                continue
            mtype = rel
            sim = round(tax.similarity(required, s.skill_id), 4)
            why = (
                f"{s.name} is related to {tax.name(required)}"
                if rel == "related"
                else f"{s.name} is a transferable skill for {tax.name(required)} (same category)"
            )
        evidence = _mention_evidence(analysis, s)
        if not evidence:
            continue  # no evidence, no credit
        strength = _strength(s.contexts)
        score = _credit(mtype, strength, config)
        ctx = ", ".join(s.contexts) or "no context"
        rationale = f"{why}; {strength} ({ctx})"
        if strength == "claimed":
            rationale += f"; credit x{config.claimed_skill_credit:g} because it is only listed"
        cand = _Candidate(mtype, s.skill_id, s.name, strength, max(0.0, min(1.0, sim)), score, evidence, rationale)
        if best is None or (cand.score, _RANK[cand.match_type]) > (best.score, _RANK[best.match_type]):
            best = cand
    return best


def _from_fulltext(analysis: ResumeAnalysis, required: str, config: ScoringConfig, tax: Taxonomy) -> Optional[_Candidate]:
    lines = analysis.document.lines
    hits: List[Tuple[int, bool]] = []
    for ln in lines:
        if not ln.text.strip():
            continue
        sect = _section_of(analysis, ln.index)
        allow_cs = sect == "skills"
        for m in tax.find_mentions(ln.text, allow_case_sensitive=allow_cs):
            if m.skill_id == required:
                hits.append((ln.index, m.via_alias))
                break
    if not hits:
        return None
    contexts = []
    evidence = []
    for idx, _ in hits[:5]:
        pos = next((k for k, l in enumerate(lines) if l.index == idx), idx)
        sect = _section_of(analysis, idx)
        contexts.append(_SECTION_CONTEXT.get(sect or "", "other"))
        evidence.append(make_evidence(lines, pos, doc_id=analysis.document.document_id, section=sect))
    strength = _strength(contexts)
    mtype = "synonym" if all(alias for _, alias in hits) else "exact"
    score = _credit(mtype, strength, config)
    rationale = (
        f"{tax.name(required)} found in the resume text ({', '.join(sorted(set(contexts)))}) "
        f"but the extractor missed it; {strength}"
    )
    if strength == "claimed":
        rationale += f"; credit x{config.claimed_skill_credit:g}"
    return _Candidate(mtype, required, tax.name(required), strength, 1.0, score, dedupe_evidence(evidence, 3), rationale)


def _match_requirement(analysis: ResumeAnalysis, req: Requirement, config: ScoringConfig, tax: Taxonomy) -> SkillMatch:
    options = [req.skill_id] + [a for a in req.alternatives if a != req.skill_id]
    best: Optional[_Candidate] = None
    for opt in options:
        c = _from_profile(analysis, opt, config, tax)
        if c is None or c.match_type not in ("exact", "synonym"):
            ft = _from_fulltext(analysis, opt, config, tax)
            if ft is not None and (c is None or ft.score >= c.score):
                c = ft
        if c and (best is None or (c.score, _RANK[c.match_type]) > (best.score, _RANK[best.match_type])):
            best = c
    if best is None:
        alt = f" (or {', '.join(tax.name(a) for a in req.alternatives)})" if req.alternatives else ""
        return SkillMatch(
            requirement_id=req.requirement_id,
            requirement_label=req.label,
            priority=req.priority,
            match_type="missing",
            evidence_strength="none",
            similarity=0.0,
            score=0.0,
            rationale=f"No evidence of {tax.name(req.skill_id)}{alt} or a related skill in the resume",
        )
    return SkillMatch(
        requirement_id=req.requirement_id,
        requirement_label=req.label,
        priority=req.priority,
        match_type=best.match_type,  # type: ignore[arg-type]
        matched_skill_id=best.skill_id,
        matched_skill_name=best.skill_name,
        evidence_strength=best.strength,  # type: ignore[arg-type]
        similarity=round(best.similarity, 4),
        score=best.score,
        rationale=best.rationale,
        evidence=best.evidence,
    )


def match_skills(analysis: ResumeAnalysis, job: JobProfile, config: ScoringConfig) -> SkillMatchResult:
    tax = get_taxonomy()
    skill_reqs = [r for r in job.requirements if r.kind == "skill" and r.skill_id]
    matches = [_match_requirement(analysis, r, config, tax) for r in skill_reqs]

    def coverage(prio: str) -> float:
        ms = [m for m in matches if m.priority.value == prio]
        if not ms:
            return 1.0
        return round(sum(1 for m in ms if m.match_type in ("exact", "synonym")) / len(ms), 4)

    req_ids = {s for r in skill_reqs for s in [r.skill_id, *r.alternatives] if s}
    matched_ids = {m.matched_skill_id for m in matches if m.matched_skill_id}
    extra: List[str] = []
    for s in analysis.profile.skills:
        if s.skill_id in matched_ids or s.skill_id in req_ids:
            continue
        if any(tax.relation(r, s.skill_id) for r in req_ids):
            continue
        if s.name not in extra:
            extra.append(s.name)

    return SkillMatchResult(
        candidate_id=analysis.profile.candidate_id,
        job_version=job.version,
        matches=matches,
        mandatory_coverage=coverage("mandatory"),
        preferred_coverage=coverage("preferred"),
        extra_skills=extra,
    )
