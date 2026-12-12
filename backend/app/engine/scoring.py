"""Scoring and ranking (ARCHITECTURE.md section 5).

Pure, deterministic arithmetic over the outputs of agents C, D and E:

    weighted_sum = sum(normalised_weight[c] * raw[c])
    penalty      = penalize: 1 - mandatory_penalty * (missing mandatory / total mandatory)
                   gate | none: 1
    final_score  = round(100 * weighted_sum * penalty, 2)
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from ..schemas.common import Evidence, Priority, Severity
from ..schemas.evaluation import (
    CRITERIA,
    CandidateBundle,
    CandidateEvaluation,
    CriterionScore,
    Ranking,
    RankingEntry,
    ScoringConfig,
    SkillMatch,
)
from ..schemas.job import JobProfile, Requirement
from .text import dedupe_evidence

MET_MATCH_TYPES = ("exact", "synonym")
TIE_EPS = 0.005

TIE_BREAK_POLICY = (
    "final score (desc); equal scores (within 0.01) ordered by mandatory coverage (desc), "
    "then required_skills (desc), then experience (desc), then candidate name (asc), then candidate id"
)
GATE_PREFIX = "candidates meeting every mandatory requirement first (gate policy); then "


def _clamp(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def _is_mandatory(p) -> bool:
    return p == Priority.MANDATORY or p == "mandatory"


def compute_penalty(config: ScoringConfig, mandatory_total: int, mandatory_met: int) -> float:
    if config.mandatory_policy != "penalize" or mandatory_total <= 0:
        return 1.0
    missing = mandatory_total - mandatory_met
    return _clamp(1.0 - config.mandatory_penalty * (missing / mandatory_total))


def compute_final(weighted_sum: float, penalty: float) -> float:
    return round(100.0 * weighted_sum * penalty, 2)


def evidence_ref(ev: Evidence) -> str:
    """Human line reference (1-based): 'L12' or 'L12-14'."""
    a, b = ev.line_start + 1, ev.line_end + 1
    return f"L{a}" if a == b else f"L{a}-{b}"


def skill_match_is_met(m: Optional[SkillMatch]) -> bool:
    return bool(m and m.score > 0 and m.match_type in MET_MATCH_TYPES)


def _skill_criterion(
    criterion: str, reqs: List[Requirement], matches: Dict[str, SkillMatch], weight: float, kind_label: str
) -> CriterionScore:
    if not reqs:
        raw = 1.0
        expl = f"no {kind_label} skills specified; scored 1.00 because there is nothing to check"
        evidence: List[Evidence] = []
    else:
        scores = [matches[r.requirement_id].score if r.requirement_id in matches else 0.0 for r in reqs]
        raw = _clamp(sum(scores) / len(scores))
        credited = sum(1 for s in scores if s > 0)
        expl = (
            f"mean credit {raw:.2f} over {len(reqs)} {kind_label} skill requirement(s); "
            f"{credited} of {len(reqs)} received credit"
        )
        ev_src = [
            e
            for r in sorted(reqs, key=lambda r: -(matches[r.requirement_id].score if r.requirement_id in matches else 0))
            if r.requirement_id in matches and matches[r.requirement_id].score > 0
            for e in matches[r.requirement_id].evidence
        ]
        evidence = dedupe_evidence(ev_src, limit=3)
    return CriterionScore(
        criterion=criterion, raw=raw, weight=weight, contribution=_clamp(raw * weight), explanation=expl, evidence=evidence
    )


def evaluate_candidate(bundle: CandidateBundle, job: JobProfile, config: ScoringConfig) -> CandidateEvaluation:
    profile = bundle.resume.profile
    weights = config.normalized_weights()
    matches: Dict[str, SkillMatch] = {m.requirement_id: m for m in bundle.skills.matches}
    checks = {c.requirement_id: c for c in bundle.experience.requirement_checks}
    exp = bundle.experience

    skill_reqs = [r for r in job.requirements if r.kind == "skill"]
    mand_skill = [r for r in skill_reqs if _is_mandatory(r.priority)]
    pref_skill = [r for r in skill_reqs if not _is_mandatory(r.priority)]

    by_kind: Dict[str, List[Requirement]] = {}
    for r in job.requirements:
        by_kind.setdefault(r.kind, []).append(r)

    def check_evidence(kinds: Tuple[str, ...], extra: List[Evidence] = ()) -> List[Evidence]:
        items: List[Evidence] = []
        for k in kinds:
            for r in by_kind.get(k, []):
                c = checks.get(r.requirement_id)
                if c and c.score > 0:
                    items.extend(c.evidence)
        items.extend(extra)
        return dedupe_evidence(items, limit=3)

    def d_criterion(criterion: str, raw: float, kinds: Tuple[str, ...], extra: List[Evidence] = ()) -> CriterionScore:
        raw = _clamp(raw)
        w = weights[criterion]
        base = exp.explanations.get(criterion, "")
        reqs = [r for k in kinds for r in by_kind.get(k, [])]
        expl = f"score {raw:.2f} from experience & qualification assessment"
        if not reqs:
            expl += f" (no {'/'.join(kinds)} requirements specified)"
        if base:
            expl += f": {base}"
        return CriterionScore(
            criterion=criterion,
            raw=raw,
            weight=w,
            contribution=_clamp(raw * w),
            explanation=expl,
            evidence=check_evidence(kinds, extra),
        )

    role_ev = [e for role in sorted(exp.roles, key=lambda r: -r.relevance) if role.relevant for e in role.evidence]
    crit: Dict[str, CriterionScore] = {
        "required_skills": _skill_criterion("required_skills", mand_skill, matches, weights["required_skills"], "mandatory"),
        "preferred_skills": _skill_criterion(
            "preferred_skills", pref_skill, matches, weights["preferred_skills"], "preferred"
        ),
        "experience": d_criterion("experience", exp.experience_score, ("experience",), role_ev),
        "education": d_criterion("education", exp.education_score, ("education",)),
        "projects_certs": d_criterion("projects_certs", exp.projects_certs_score, ("certification",)),
    }
    criteria = [crit[c] for c in CRITERIA]
    weighted_sum = _clamp(sum(c.contribution for c in criteria))

    # ---- mandatory requirements (all kinds)
    mandatory = [r for r in job.requirements if _is_mandatory(r.priority)]
    met_ids: List[str] = []
    missing_labels: List[str] = []
    for r in mandatory:
        if r.kind == "skill":
            ok = skill_match_is_met(matches.get(r.requirement_id))
        else:
            c = checks.get(r.requirement_id)
            ok = bool(c and c.status == "met")
        if ok:
            met_ids.append(r.requirement_id)
        else:
            missing_labels.append(r.label)
    total, met = len(mandatory), len(met_ids)
    penalty = compute_penalty(config, total, met)
    final = compute_final(weighted_sum, penalty)

    # ---- confidence and human review
    fc = profile.extraction.field_confidence
    confidence = (sum(fc.values()) / len(fc)) if fc else 0.7
    mand_ids = {r.requirement_id for r in mandatory}
    reasons: List[str] = []
    gaps = bundle.gaps.gaps

    def gap_is_mandatory(g) -> bool:
        return g.category == "missing_mandatory" or (g.requirement_id in mand_ids if g.requirement_id else False)

    n_not_extracted = sum(1 for g in gaps if g.status == "not_extracted")
    n_amb_mand = sum(1 for g in gaps if g.status == "ambiguous" and gap_is_mandatory(g))
    confidence = confidence - 0.1 * n_not_extracted - 0.05 * n_amb_mand
    confidence = round(_clamp(confidence, 0.1, 1.0), 4)
    if confidence < 0.6:
        reasons.append(f"low confidence {confidence:.2f} (< 0.60)")
    if any(g.category == "extraction_failure" for g in gaps):
        reasons.append("extraction failure reported for this resume")
    for g in gaps:
        if g.status == "not_extracted" and gap_is_mandatory(g):
            reasons.append(f"mandatory item present in text but not extracted: {g.message}")
    qa = bundle.extraction_qa
    if qa:
        for c in qa.checks:
            if "injection" in c.name.lower() and not c.passed:
                reasons.append(f"possible prompt-injection text: {c.detail}")

    # ---- strengths / weaknesses
    strengths: List[str] = []
    met_skill = [
        matches[r.requirement_id]
        for r in mand_skill
        if r.requirement_id in met_ids and matches[r.requirement_id].evidence
    ]
    met_skill.sort(key=lambda m: (m.evidence_strength != "demonstrated", -m.score, m.requirement_label))
    for m in met_skill[:5]:
        ev = m.evidence[0]
        where = f"{ev.section or 'resume'} {evidence_ref(ev)}"
        strengths.append(f"{m.requirement_label} — {m.match_type} match, {m.evidence_strength} ({where})")
    for r in job.requirements:
        c = checks.get(r.requirement_id)
        if c and c.status == "met" and c.evidence:
            ev = c.evidence[0]
            strengths.append(f"{c.label} — met: {c.detail} ({ev.section or 'resume'} {evidence_ref(ev)})")
    weaknesses = [f"Missing mandatory requirement: {lbl}" for lbl in missing_labels]
    for g in gaps:
        if g.severity == Severity.CRITICAL and g.category != "missing_mandatory":
            weaknesses.append(f"{g.message} ({g.status})")

    return CandidateEvaluation(
        candidate_id=profile.candidate_id,
        candidate_name=profile.display_name,
        job_version=job.version,
        config_version=config.version,
        criteria=criteria,
        weighted_sum=weighted_sum,
        mandatory_total=total,
        mandatory_met=met,
        mandatory_missing=missing_labels,
        penalty_factor=penalty,
        final_score=final,
        rank=None,
        confidence=confidence,
        needs_human_review=bool(reasons),
        review_reasons=reasons,
        strengths=strengths,
        weaknesses=weaknesses,
    )


def _crit(ev: CandidateEvaluation, name: str) -> float:
    return next((c.raw for c in ev.criteria if c.criterion == name), 0.0)


def mandatory_coverage(ev: CandidateEvaluation) -> float:
    return ev.mandatory_met / ev.mandatory_total if ev.mandatory_total else 1.0


def is_complete(ev: CandidateEvaluation) -> bool:
    return ev.mandatory_met >= ev.mandatory_total


def sort_key(ev: CandidateEvaluation, policy: str):
    gate = 0 if (policy != "gate" or is_complete(ev)) else 1
    return (
        gate,
        -ev.final_score,
        -mandatory_coverage(ev),
        -_crit(ev, "required_skills"),
        -_crit(ev, "experience"),
        ev.candidate_name.lower(),
        ev.candidate_id,
    )


def _decider(a: CandidateEvaluation, b: CandidateEvaluation) -> str:
    """Why `a` is placed above `b` when their final scores tie."""
    if mandatory_coverage(a) != mandatory_coverage(b):
        return f"mandatory coverage {a.mandatory_met}/{a.mandatory_total} vs {b.mandatory_met}/{b.mandatory_total}"
    for c in ("required_skills", "experience"):
        if _crit(a, c) != _crit(b, c):
            return f"{c} {_crit(a, c):.2f} vs {_crit(b, c):.2f}"
    if a.candidate_name.lower() != b.candidate_name.lower():
        return "candidate name (alphabetical)"
    return "candidate id"


def rank_candidates(
    bundles: List[CandidateBundle],
    job: JobProfile,
    config: ScoringConfig,
    *,
    ranking_id: str,
    job_id: str,
    previous: Optional[Ranking] = None,
) -> Ranking:
    policy = config.mandatory_policy
    evals = [evaluate_candidate(b, job, config) for b in bundles]
    evals.sort(key=lambda e: sort_key(e, policy))

    notes: Dict[int, List[str]] = {}
    for i in range(len(evals) - 1):
        a, b = evals[i], evals[i + 1]
        if abs(a.final_score - b.final_score) < TIE_EPS:
            if policy == "gate" and is_complete(a) != is_complete(b):
                why = "mandatory gate (all mandatory requirements met)"
            else:
                why = _decider(a, b)
            notes.setdefault(i, []).append(f"tied at {a.final_score:.2f} with {b.candidate_name}; placed above by {why}")
            notes.setdefault(i + 1, []).append(
                f"tied at {b.final_score:.2f} with {a.candidate_name}; placed below by {why}"
            )

    prev_ranks = {e.candidate_id: e.rank for e in previous.entries} if previous else {}
    entries: List[RankingEntry] = []
    final_evals: List[CandidateEvaluation] = []
    for i, ev in enumerate(evals):
        ev = ev.model_copy(update={"rank": i + 1, "tie_break": "; ".join(notes[i]) if i in notes else None})
        final_evals.append(ev)
        entries.append(
            RankingEntry(
                rank=i + 1,
                candidate_id=ev.candidate_id,
                candidate_name=ev.candidate_name,
                final_score=ev.final_score,
                previous_rank=prev_ranks.get(ev.candidate_id),
            )
        )
    return Ranking(
        ranking_id=ranking_id,
        job_id=job_id,
        job_version=job.version,
        config_version=config.version,
        entries=entries,
        evaluations=final_evals,
        tie_break_policy=(GATE_PREFIX + TIE_BREAK_POLICY) if policy == "gate" else TIE_BREAK_POLICY,
    )
