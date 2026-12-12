"""Candidate evaluation reports (Agent G): structured claims, Markdown and PDF.

Only data from the inputs is used. Strength and fact claims always carry
resume evidence; claims without evidence are not emitted as strengths/facts.
"""
from __future__ import annotations

import io
import re
from typing import Dict, List
from xml.sax.saxutils import escape

from ..schemas.evaluation import CandidateBundle, CandidateEvaluation, CandidateReport, Ranking, ReportClaim
from ..schemas.job import JobProfile
from .scoring import evidence_ref, skill_match_is_met

DISCLAIMER = (
    "Decision support only. This report was generated automatically from the submitted documents and the "
    "stated job requirements; a qualified person must make the final hiring decision. Missing evidence is "
    "not proof of missing ability. Only job-related evidence was scored; no protected characteristics were used "
    "(such as age, gender, marital status, nationality, religion or photographs)."
)

GAP_STATUS_TITLES = (("absent", "Absent"), ("not_extracted", "Not extracted"), ("ambiguous", "Ambiguous"))


def _cell(s) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def _quote(ev, n: int = 140) -> str:
    t = ev.text if len(ev.text) <= n else ev.text[: n - 1] + "…"
    return f"{evidence_ref(ev)}: “{t}”"


def _find_eval(ranking: Ranking, candidate_id: str) -> CandidateEvaluation:
    for ev in ranking.evaluations:
        if ev.candidate_id == candidate_id:
            return ev
    raise ValueError(f"candidate {candidate_id} is not in ranking {ranking.ranking_id}")


def build_report(job: JobProfile, ranking: Ranking, bundle: CandidateBundle) -> CandidateReport:
    profile = bundle.resume.profile
    ev = _find_eval(ranking, profile.candidate_id)
    entry = next(e for e in ranking.entries if e.candidate_id == profile.candidate_id)
    rank, total = entry.rank, len(ranking.entries)
    headline = (
        f"Rank {rank} of {total} · {ev.final_score:.2f} / 100 · "
        f"meets {ev.mandatory_met} of {ev.mandatory_total} mandatory requirements"
    )

    claims: List[ReportClaim] = []
    claims.append(
        ReportClaim(
            kind="score",
            text=(
                f"Final score {ev.final_score:.2f} = 100 × weighted sum {ev.weighted_sum:.4f} "
                f"× mandatory factor {ev.penalty_factor:.4f}"
            ),
        )
    )
    for c in ev.criteria:
        claims.append(
            ReportClaim(
                kind="score",
                text=f"{c.criterion}: raw {c.raw:.2f} × weight {c.weight:.4f} = {c.contribution:.4f}",
                evidence=c.evidence,
            )
        )

    matches = bundle.skills.matches
    # strengths: credited skill matches and met requirement checks, always with evidence
    for m in matches:
        if skill_match_is_met(m) and m.evidence:
            claims.append(
                ReportClaim(
                    kind="strength",
                    text=f"{m.requirement_label} — {m.match_type} match ({m.evidence_strength}), credit {m.score:.2f}",
                    evidence=m.evidence[:2],
                )
            )
    for c in bundle.experience.requirement_checks:
        if c.status == "met" and c.evidence:
            claims.append(ReportClaim(kind="strength", text=f"{c.label} — met: {c.detail}", evidence=c.evidence[:2]))
    # weaknesses
    for lbl in ev.mandatory_missing:
        req = next((r for r in job.requirements if r.label == lbl), None)
        claims.append(
            ReportClaim(
                kind="weakness",
                text=f"Missing mandatory requirement: {lbl}",
                evidence=list(req.evidence[:1]) if req else [],
            )
        )
    for m in matches:
        if m.match_type in ("related", "transferable") and m.evidence:
            claims.append(
                ReportClaim(
                    kind="weakness",
                    text=(
                        f"{m.requirement_label}: only a {m.match_type} skill found"
                        f" ({m.matched_skill_name or m.matched_skill_id}), credit {m.score:.2f}"
                    ),
                    evidence=m.evidence[:1],
                )
            )
    # gaps
    for g in bundle.gaps.gaps:
        claims.append(ReportClaim(kind="gap", text=f"[{g.status}] {g.message}", evidence=g.evidence[:2]))
    # facts (only with evidence)
    for role in profile.experience:
        if not role.evidence:
            continue
        dur = f", {role.duration_months} months" if role.duration_months is not None else ", duration not stated"
        what = " at ".join(x for x in (role.title, role.company) if x) or "Role"
        claims.append(ReportClaim(kind="fact", text=f"{what}{dur}", evidence=role.evidence[:1]))
    for ed in profile.education:
        if not ed.evidence:
            continue
        what = ", ".join(x for x in (ed.degree, ed.field_of_study, ed.institution) if x) or "Education entry"
        claims.append(ReportClaim(kind="fact", text=what, evidence=ed.evidence[:1]))
    for cert in profile.certifications:
        if cert.evidence:
            claims.append(ReportClaim(kind="fact", text=f"Certification: {cert.name}", evidence=cert.evidence[:1]))

    markdown = _markdown(job, ev, bundle, headline, rank, total)
    return CandidateReport(
        candidate_id=profile.candidate_id,
        candidate_name=ev.candidate_name,
        job_id=ranking.job_id,
        job_version=ranking.job_version,
        config_version=ranking.config_version,
        rank=rank,
        total_candidates=total,
        final_score=ev.final_score,
        headline=headline,
        claims=claims,
        markdown=markdown,
        disclaimer=DISCLAIMER,
    )


def _markdown(job: JobProfile, ev: CandidateEvaluation, bundle: CandidateBundle, headline: str, rank: int, total: int) -> str:
    profile = bundle.resume.profile
    exp = bundle.experience
    out: List[str] = [f"# {ev.candidate_name} — {job.title}", "", f"**{headline}**", ""]

    out += ["## Summary", ""]
    out.append(
        f"- Final score: {ev.final_score:.2f} / 100 (rank {rank} of {total}); "
        f"weighted sum {ev.weighted_sum:.4f} × mandatory factor {ev.penalty_factor:.4f}"
    )
    out.append(f"- Mandatory requirements met: {ev.mandatory_met} of {ev.mandatory_total}")
    if ev.tie_break:
        out.append(f"- Tie-break: {ev.tie_break}")
    for s in ev.strengths:
        out.append(f"- Strength: {s}")
    for w in ev.weaknesses:
        out.append(f"- Weakness: {w}")
    out.append("")

    out += ["## Score breakdown", "", "| Criterion | Raw | Weight | Contribution |", "|---|---|---|---|"]
    for c in ev.criteria:
        out.append(f"| {c.criterion} | {c.raw:.2f} | {c.weight:.4f} | {c.contribution:.4f} |")
    out.append(f"| **Weighted sum** | | | {ev.weighted_sum:.4f} |")
    out.append("")
    for c in ev.criteria:
        out.append(f"- {c.criterion}: {c.explanation}")
    out.append("")

    out += [
        "## Matched skills",
        "",
        "| Requirement | Priority | Match type | Strength | Credit | Evidence |",
        "|---|---|---|---|---|---|",
    ]
    for m in bundle.skills.matches:
        evq = "; ".join(_quote(e) for e in m.evidence[:2]) or "—"
        pr = m.priority.value if hasattr(m.priority, "value") else m.priority
        out.append(
            f"| {_cell(m.requirement_label)} | {pr} | {m.match_type} | {m.evidence_strength} | "
            f"{m.score:.2f} | {_cell(evq)} |"
        )
    out.append("")

    out += ["## Missing and uncertain information", ""]
    gaps = bundle.gaps.gaps
    if not gaps:
        out.append("No gaps were detected.")
    for status, title in GAP_STATUS_TITLES:
        group = [g for g in gaps if g.status == status]
        if not group:
            continue
        out.append(f"### {title}")
        for g in group:
            sev = g.severity.value if hasattr(g.severity, "value") else g.severity
            ref = f" ({_quote(g.evidence[0])})" if g.evidence else ""
            out.append(f"- [{sev}] {g.category}: {g.message}{ref}")
        out.append("")
    out.append("")

    out += ["## Experience", ""]
    if exp.total_months is not None:
        out.append(f"- Total experience: {exp.total_months} months")
    if exp.relevant_months is not None:
        out.append(f"- Relevant experience: {exp.relevant_months} months")
    for role in exp.roles:
        what = " at ".join(x for x in (role.title, role.company) if x) or f"Role {role.index + 1}"
        dur = f"{role.duration_months} months" if role.duration_months is not None else "duration not stated"
        ref = f" — {_quote(role.evidence[0])}" if role.evidence else ""
        out.append(f"- {what} ({dur}); relevance {role.relevance:.2f}: {role.rationale}{ref}")
    for c in exp.requirement_checks:
        out.append(f"- Requirement “{c.label}”: {c.status} — {c.detail}")
    for inc in exp.inconsistencies:
        out.append(f"- Inconsistency: {inc}")
    out.append("")

    out += ["## Education", ""]
    if not profile.education:
        out.append("No education entries were extracted.")
    for ed in profile.education:
        what = ", ".join(x for x in (ed.degree, ed.field_of_study, ed.institution) if x) or "Education entry"
        when = " – ".join(x for x in (ed.start, ed.end) if x)
        ref = f" — {_quote(ed.evidence[0])}" if ed.evidence else ""
        out.append(f"- {what}{f' ({when})' if when else ''}{ref}")
    out.append("")

    out += ["## Projects & certifications", ""]
    if not profile.projects and not profile.certifications:
        out.append("No projects or certifications were extracted.")
    for p in profile.projects:
        ref = f" — {_quote(p.evidence[0])}" if p.evidence else ""
        out.append(f"- Project: {p.name}{ref}")
    for cert in profile.certifications:
        det = ", ".join(x for x in (cert.issuer, cert.date) if x)
        ref = f" — {_quote(cert.evidence[0])}" if cert.evidence else ""
        out.append(f"- Certification: {cert.name}{f' ({det})' if det else ''}{ref}")
    if exp.relevant_projects:
        out.append(f"- Relevant projects: {', '.join(exp.relevant_projects)}")
    out.append("")

    out += ["## Confidence & human review", ""]
    out.append(f"- Confidence: {ev.confidence:.2f}")
    out.append(f"- Needs human review: {'yes' if ev.needs_human_review else 'no'}")
    for r in ev.review_reasons:
        out.append(f"- Reason: {r}")
    out.append("")

    out += ["## Disclaimer", "", DISCLAIMER, ""]
    return "\n".join(out)


# ------------------------------------------------------------------ PDF
_BOLD = re.compile(r"\*\*(.+?)\*\*")


def _inline(text: str) -> str:
    return _BOLD.sub(r"<b>\1</b>", escape(text))


def render_pdf(report: CandidateReport) -> bytes:
    """Render the report's Markdown as a PDF using reportlab platypus."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    body, small = styles["BodyText"], styles["BodyText"].clone("small", fontSize=7.5, leading=9)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=f"ASCEND report — {report.candidate_name}",
    )
    story: List = []
    table_rows: List[List[str]] = []

    def flush_table() -> None:
        if not table_rows:
            return
        data = [[Paragraph(_inline(c), small) for c in row] for row in table_rows]
        t = Table(data, repeatRows=1, hAlign="LEFT")
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8ef")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.extend([t, Spacer(1, 4)])
        table_rows.clear()

    for line in report.markdown.splitlines():
        s = line.strip()
        if s.startswith("|"):
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s.strip("|"))]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            table_rows.append(cells)
            continue
        flush_table()
        if not s:
            story.append(Spacer(1, 3))
        elif s.startswith("### "):
            story.append(Paragraph(_inline(s[4:]), styles["Heading3"]))
        elif s.startswith("## "):
            story.append(Paragraph(_inline(s[3:]), styles["Heading2"]))
        elif s.startswith("# "):
            story.append(Paragraph(_inline(s[2:]), styles["Heading1"]))
        elif s.startswith("- "):
            story.append(Paragraph(_inline(s[2:]), body, bulletText="•"))
        else:
            story.append(Paragraph(_inline(s), body))
    flush_table()
    doc.build(story)
    return buf.getvalue()
