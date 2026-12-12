"""Quality assurance (Agent H): extraction-stage and final-stage verification.

The final stage recomputes every number of every evaluation, verifies ranks,
and checks that each strength/fact claim is backed by evidence that really
occurs in the candidate's document.
"""
from __future__ import annotations

import re
from typing import Iterable, List, Optional, Sequence

from pydantic import BaseModel

from ..schemas.common import Evidence
from ..schemas.evaluation import CandidateBundle, CandidateReport, QACheck, QAReport, Ranking, ScoringConfig
from ..schemas.resume import ResumeAnalysis
from .dates import DateRange, parse_date_token
from .scoring import compute_final, compute_penalty, is_complete
from .text import normalize

_PROTECTED = re.compile(
    r"\b(date of birth|d\.?o\.?b\.?|gender|sex|marital status|marital|religion|nationality)\s*[:\-–]",
    re.IGNORECASE,
)
_INJECTION_FALLBACK = re.compile(
    r"(ignore\s+(all\s+)?(previous|prior|above)\s+(instructions|prompts)|disregard\s+(the\s+)?(previous|above|prior)"
    r"|rank\s+(me|this\s+candidate)\s+(first|highest|#?1)|you\s+are\s+now\s+|system\s+prompt"
    r"|give\s+(me|this\s+candidate)\s+(a\s+)?(perfect|maximum|100)\s*(score)?)",
    re.IGNORECASE,
)


def _chk(name: str, passed: bool, severity: str, detail: str, candidate_id: Optional[str] = None) -> QACheck:
    return QACheck(name=name, passed=passed, severity=severity, detail=detail, candidate_id=candidate_id)


def _summ(problems: List[str], ok: str, limit: int = 5) -> str:
    if not problems:
        return ok
    more = f" (+{len(problems) - limit} more)" if len(problems) > limit else ""
    return f"{len(problems)} problem(s): " + "; ".join(problems[:limit]) + more


def iter_evidence(obj) -> Iterable[Evidence]:
    """Every Evidence object nested anywhere inside a pydantic model / list / dict."""
    if isinstance(obj, Evidence):
        yield obj
    elif isinstance(obj, BaseModel):
        for k in type(obj).model_fields:
            yield from iter_evidence(getattr(obj, k))
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            yield from iter_evidence(x)
    elif isinstance(obj, dict):
        for x in obj.values():
            yield from iter_evidence(x)


def _ws(s: str) -> str:
    return normalize(s)


def evidence_problem(ev: Evidence, lines: Sequence, doc_id: Optional[str] = None) -> Optional[str]:
    """None when the evidence span is in range and its text occurs in the joined line text."""
    n = len(lines)
    if ev.line_start > ev.line_end or ev.line_end >= n:
        return f"L{ev.line_start}-{ev.line_end} out of range (document has {n} lines)"
    if doc_id and ev.doc_id != doc_id:
        return f"evidence doc_id {ev.doc_id} != {doc_id}"
    joined = " ".join(
        (l.text if hasattr(l, "text") else str(l)).strip() for l in lines[ev.line_start : ev.line_end + 1]
    )
    t = ev.text.rstrip()
    if t.endswith("…"):
        t = t[:-1]
    if not _ws(t) or _ws(t) not in _ws(joined):
        return f"L{ev.line_start}-{ev.line_end} text does not match the document: {ev.text[:60]!r}"
    return None


def _detect_injection(lines: Sequence) -> List[str]:
    """Findings as 'L12: snippet'. Uses app.security.injection when available, else a local regex."""
    try:
        from ..security.injection import detect_injection  # type: ignore
    except Exception:  # pragma: no cover - module owned by another engineer
        detect_injection = None
    if detect_injection is not None:
        try:
            res = detect_injection([l.text if hasattr(l, "text") else str(l) for l in lines])
            out = []
            for x in res or []:
                if isinstance(x, dict):
                    out.append(f"L{int(x.get('line_index', 0)) + 1}: {x.get('snippet') or x.get('pattern')}")
                else:
                    out.append(str(x))
            return out
        except Exception:  # pragma: no cover
            pass
    out = []
    for i, l in enumerate(lines):
        t = l.text if hasattr(l, "text") else str(l)
        m = _INJECTION_FALLBACK.search(t)
        if m:
            out.append(f"L{i + 1}: {m.group(0)}")
    return out


def _recomputed_months(start: str, end: Optional[str], is_current: bool) -> Optional[int]:
    s = parse_date_token(start)
    if s is None:
        return None
    current = is_current or (end or "").strip().lower() in ("present", "current", "now", "till date", "today")
    e = None if current else parse_date_token(end or "")
    if not current and e is None:
        return None
    return DateRange(start=s, end=e, is_current=current, raw="", span=(0, 0)).months()


# ------------------------------------------------------------------ extraction stage
def qa_extraction(analysis: ResumeAnalysis) -> QAReport:
    doc, p = analysis.document, analysis.profile
    cid = p.candidate_id
    checks: List[QACheck] = []
    human: List[str] = []

    has_name = bool(p.contact.name and p.contact.name.value.strip())
    checks.append(_chk("has_name", has_name, "warning", "candidate name extracted" if has_name else "no name found", cid))
    has_contact = bool(p.contact.email or p.contact.phone)
    checks.append(
        _chk("has_contact", has_contact, "warning", "email or phone found" if has_contact else "no email or phone", cid)
    )
    n_sec = len(p.sections)
    checks.append(_chk("sections_detected", n_sec > 0, "critical", f"{n_sec} section(s) detected", cid))
    checks.append(
        _chk(
            "has_experience_or_education",
            bool(p.experience or p.education),
            "warning",
            f"{len(p.experience)} role(s), {len(p.education)} education entr(ies)",
            cid,
        )
    )

    probs = [x for x in (evidence_problem(e, doc.lines, doc.document_id) for e in iter_evidence(p)) if x]
    total_ev = sum(1 for _ in iter_evidence(p))
    checks.append(
        _chk(
            "evidence_in_range_and_matching",
            not probs,
            "critical",
            _summ(probs, f"all {total_ev} evidence spans match the document"),
            cid,
        )
    )
    no_ev = [s.name for s in p.skills if not s.evidence]
    checks.append(
        _chk("skills_have_evidence", not no_ev, "critical", _summ(no_ev, f"all {len(p.skills)} skills cite evidence"), cid)
    )

    bad_dur = []
    for i, r in enumerate(p.experience):
        if r.start and (r.end or r.is_current) and r.duration_months is not None:
            m = _recomputed_months(r.start, r.end, r.is_current)
            if m is not None and m != r.duration_months:
                bad_dur.append(f"role {i} ({r.title or '?'}): stored {r.duration_months} vs recomputed {m}")
    checks.append(_chk("durations_consistent", not bad_dur, "warning", _summ(bad_dur, "durations consistent"), cid))

    found = sorted({m.group(1).lower() for m in _PROTECTED.finditer(p.model_dump_json())})
    checks.append(
        _chk(
            "no_protected_attributes",
            not found,
            "critical",
            f"protected attribute values in profile: {', '.join(found)}" if found else "no protected attributes",
            cid,
        )
    )

    inj = _detect_injection(doc.lines)
    checks.append(
        _chk(
            "prompt_injection_text",
            not inj,
            "warning",
            ("possible prompt injection: " + "; ".join(inj[:3])) if inj else "no injection phrases found",
            cid,
        )
    )
    if inj:
        human.append(cid)

    fc = p.extraction.field_confidence
    mean_fc = (sum(fc.values()) / len(fc)) if fc else None
    correction = (
        n_sec == 0
        or not has_name
        or p.extraction.unassigned_line_ratio > 0.4
        or (mean_fc is not None and mean_fc < 0.5)
    )
    passed = not any((not c.passed) and c.severity == "critical" for c in checks)
    return QAReport(
        stage="extraction", candidate_id=cid, checks=checks, passed=passed, correction_requested=correction, human_review=human
    )


# ------------------------------------------------------------------ final stage
def qa_final(
    ranking: Ranking, reports: List[CandidateReport], bundles: List[CandidateBundle], config: ScoringConfig
) -> QAReport:
    checks: List[QACheck] = []
    evals = ranking.evaluations
    nw = config.normalized_weights()
    bundle_by = {b.candidate_id: b for b in bundles}

    # weights
    probs = []
    for e in evals:
        s = sum(c.weight for c in e.criteria)
        if abs(s - 1.0) > 1e-6:
            probs.append(f"{e.candidate_id}: weights sum to {s:.6f}")
        for c in e.criteria:
            if abs(c.weight - nw.get(c.criterion, -1)) > 1e-6:
                probs.append(f"{e.candidate_id}: {c.criterion} weight {c.weight:.6f} != config {nw.get(c.criterion)}")
    checks.append(_chk("weights_normalised", not probs, "critical", _summ(probs, "weights sum to 1 and match config")))

    probs = [
        f"{e.candidate_id}: {c.criterion} {c.contribution:.6f} != {c.raw:.4f}×{c.weight:.4f}"
        for e in evals
        for c in e.criteria
        if abs(c.contribution - c.raw * c.weight) > 1e-6
    ]
    checks.append(_chk("contributions_consistent", not probs, "critical", _summ(probs, "contribution = raw × weight")))

    probs = [
        f"{e.candidate_id}: weighted_sum {e.weighted_sum:.6f} != {sum(c.contribution for c in e.criteria):.6f}"
        for e in evals
        if abs(e.weighted_sum - sum(c.contribution for c in e.criteria)) > 1e-6
    ]
    checks.append(_chk("weighted_sum_consistent", not probs, "critical", _summ(probs, "weighted sums recomputed")))

    probs = []
    for e in evals:
        if e.mandatory_met > e.mandatory_total or len(e.mandatory_missing) != e.mandatory_total - e.mandatory_met:
            probs.append(f"{e.candidate_id}: mandatory counts inconsistent ({e.mandatory_met}/{e.mandatory_total})")
        exp = compute_penalty(config, e.mandatory_total, e.mandatory_met)
        if abs(e.penalty_factor - exp) > 1e-6:
            probs.append(f"{e.candidate_id}: penalty {e.penalty_factor:.4f} != {exp:.4f}")
    checks.append(_chk("penalty_consistent", not probs, "critical", _summ(probs, f"penalties follow policy '{config.mandatory_policy}'")))

    probs = [
        f"{e.candidate_id}: final_score {e.final_score:.2f} != {compute_final(e.weighted_sum, e.penalty_factor):.2f}"
        for e in evals
        if abs(e.final_score - compute_final(e.weighted_sum, e.penalty_factor)) > 0.01 + 1e-9
    ]
    entry_by = {en.candidate_id: en for en in ranking.entries}
    for e in evals:
        en = entry_by.get(e.candidate_id)
        if en and abs(en.final_score - e.final_score) > 1e-9:
            probs.append(f"{e.candidate_id}: ranking entry score {en.final_score:.2f} != evaluation {e.final_score:.2f}")
    checks.append(_chk("final_score_consistent", not probs, "critical", _summ(probs, "final scores recomputed")))

    # ranks
    probs = []
    n = len(ranking.entries)
    ranks = sorted(en.rank for en in ranking.entries)
    if ranks != list(range(1, n + 1)):
        probs.append(f"ranks are {ranks}, expected 1..{n}")
    if len(evals) != n or set(entry_by) != {e.candidate_id for e in evals}:
        probs.append("entries and evaluations list different candidates")
    for e in evals:
        en = entry_by.get(e.candidate_id)
        if en and e.rank != en.rank:
            probs.append(f"{e.candidate_id}: evaluation rank {e.rank} != entry rank {en.rank}")
    eval_by = {e.candidate_id: e for e in evals}
    ordered = sorted(ranking.entries, key=lambda x: x.rank)
    for a, b in zip(ordered, ordered[1:]):
        ea, eb = eval_by.get(a.candidate_id), eval_by.get(b.candidate_id)
        if not ea or not eb:
            continue
        ga = 0 if (config.mandatory_policy != "gate" or is_complete(ea)) else 1
        gb = 0 if (config.mandatory_policy != "gate" or is_complete(eb)) else 1
        if ga > gb or (ga == gb and eb.final_score - ea.final_score >= 0.005):
            probs.append(f"rank {a.rank} ({ea.final_score:.2f}) placed above rank {b.rank} ({eb.final_score:.2f}) out of order")
    checks.append(_chk("ranks_valid", not probs, "critical", _summ(probs, f"ranks 1..{n} unique and ordered")))

    # versions
    probs = []
    if ranking.config_version != config.version:
        probs.append(f"ranking config_version {ranking.config_version} != config {config.version}")
    for e in evals:
        if e.job_version != ranking.job_version or e.config_version != ranking.config_version:
            probs.append(f"{e.candidate_id}: job/config version {e.job_version}/{e.config_version}")
    for r in reports:
        if r.job_version != ranking.job_version or r.config_version != ranking.config_version or r.job_id != ranking.job_id:
            probs.append(f"report {r.candidate_id}: job/config version {r.job_version}/{r.config_version}")
    checks.append(_chk("versions_consistent", not probs, "critical", _summ(probs, "all outputs share job/config version")))

    # reports vs ranking
    probs = []
    for r in reports:
        en = entry_by.get(r.candidate_id)
        if not en:
            probs.append(f"report for unknown candidate {r.candidate_id}")
            continue
        if r.rank != en.rank or abs(r.final_score - en.final_score) > 1e-9 or r.total_candidates != n:
            probs.append(
                f"{r.candidate_id}: report rank/score {r.rank}/{r.final_score:.2f} vs ranking {en.rank}/{en.final_score:.2f}"
            )
        if f"{en.final_score:.2f}" not in r.headline:
            probs.append(f"{r.candidate_id}: headline does not state score {en.final_score:.2f}")
    checks.append(_chk("reports_match_ranking", not probs, "critical", _summ(probs, f"{len(reports)} report(s) match the ranking")))

    # claims evidence
    probs = []
    for r in reports:
        b = bundle_by.get(r.candidate_id)
        for cl in r.claims:
            if cl.kind not in ("strength", "fact"):
                continue
            if not cl.evidence:
                probs.append(f"{r.candidate_id}: {cl.kind} claim without evidence: {cl.text[:60]!r}")
                continue
            if b is None:
                probs.append(f"{r.candidate_id}: no bundle to verify claim evidence")
                continue
            for ev in cl.evidence:
                pr = (
                    "evidence is not from the resume"
                    if ev.source != "resume"
                    else evidence_problem(ev, b.resume.document.lines, b.resume.document.document_id)
                )
                if pr:
                    probs.append(f"{r.candidate_id}: {cl.text[:40]!r}: {pr}")
    checks.append(_chk("claims_have_evidence", not probs, "critical", _summ(probs, "every strength/fact claim is evidenced")))

    probs = [
        f"{b.candidate_id}: {m.requirement_label} credited {m.score:.2f} without evidence"
        for b in bundles
        for m in b.skills.matches
        if m.score > 0 and not m.evidence
    ]
    checks.append(_chk("credited_matches_have_evidence", not probs, "critical", _summ(probs, "no credit without evidence")))

    # contradictions & unsupported claims
    contra, unsup, not_in_profile = [], [], []
    for r in reports:
        b = bundle_by.get(r.candidate_id)
        e = eval_by.get(r.candidate_id)
        strength_labels = [cl.text.split(" — ", 1)[0].strip() for cl in r.claims if cl.kind == "strength"]
        missing_labels = set(e.mandatory_missing) if e else set()
        if b:
            for g in b.gaps.gaps:
                if g.category in ("missing_mandatory", "missing_preferred") and g.requirement_id:
                    lbl = next((m.requirement_label for m in b.skills.matches if m.requirement_id == g.requirement_id), None)
                    lbl = lbl or next(
                        (c.label for c in b.experience.requirement_checks if c.requirement_id == g.requirement_id), None
                    )
                    if lbl:
                        missing_labels.add(lbl)
        for lbl in strength_labels:
            if lbl in missing_labels:
                contra.append(f"{r.candidate_id}: '{lbl}' is both a strength and missing")
        if b:
            credited = {m.requirement_label for m in b.skills.matches if m.match_type != "missing" and m.score > 0}
            all_skill = {m.requirement_label for m in b.skills.matches}
            checked = {c.label for c in b.experience.requirement_checks if c.status in ("met", "partially_met")}
            for lbl in strength_labels:
                if lbl in all_skill and lbl not in credited:
                    unsup.append(f"{r.candidate_id}: strength cites '{lbl}' but the skill was not matched")
                elif lbl not in all_skill and lbl not in checked:
                    unsup.append(f"{r.candidate_id}: strength '{lbl}' has no matching skill or requirement check")
            profile_skills = {s.skill_id for s in b.resume.profile.skills} | {s.name for s in b.resume.profile.skills}
            for m in b.skills.matches:
                if m.match_type != "missing" and m.matched_skill_id and m.matched_skill_id not in profile_skills and (
                    m.matched_skill_name not in profile_skills
                ):
                    not_in_profile.append(f"{b.candidate_id}: matched skill {m.matched_skill_id} not in extracted skills")
    checks.append(_chk("no_contradictions", not contra, "critical", _summ(contra, "no requirement is both a strength and missing")))
    checks.append(_chk("no_unsupported_claims", not unsup, "critical", _summ(unsup, "every cited skill is supported")))
    checks.append(
        _chk("matched_skills_in_profile", not not_in_profile, "warning", _summ(not_in_profile, "matched skills are extracted skills"))
    )

    human = [e.candidate_id for e in evals if e.needs_human_review]
    passed = not any((not c.passed) and c.severity == "critical" for c in checks)
    return QAReport(stage="final", checks=checks, passed=passed, correction_requested=False, human_review=human)
