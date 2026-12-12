import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, CRITERION_COLOR, CRITERION_LABEL, errMsg, fmtPct, type CandidateDetail, type Evidence, type GapStatus, type MatchType } from "../api";
import { useJob } from "../store";
import { FlipCard } from "../components/three";
import { Bar, Chip, Empty, ErrorBox, EvidenceQuote, Loading, Markdown, NeedJob, PageHeader, Panel, SeverityChip } from "../components/ui";

const MATCH_TONE: Record<MatchType, "ok" | "lime" | "info" | "warn" | "bad"> = {
  exact: "ok",
  synonym: "lime",
  related: "info",
  transferable: "warn",
  missing: "bad",
};
const GAP_TITLE: Record<GapStatus, string> = {
  absent: "Absent - not found in the resume text",
  not_extracted: "Not extracted - present in text, missed by extraction",
  ambiguous: "Ambiguous - present but insufficiently supported",
};

export default function CandidateDetailPage() {
  const { cid } = useParams();
  const { job, jobError } = useJob();
  const [d, setD] = useState<CandidateDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [hl, setHl] = useState<Evidence | null>(null);
  const viewerRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async () => {
    if (!job || !cid) return;
    setErr(null);
    try {
      setD(await api.getCandidate(job.job_id, cid));
    } catch (e) {
      setErr(errMsg(e));
    }
  }, [job, cid]);
  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!hl || !viewerRef.current) return;
    const el = viewerRef.current.querySelector(`[data-line="${hl.line_start}"]`);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [hl]);

  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;
  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!d) return <Loading label="Loading candidate" />;

  const p = d.profile;
  const ev = d.evaluation;
  const name = ev?.candidate_name ?? p?.contact.name?.value ?? d.summary.name ?? d.summary.file_name;
  const show = (e: Evidence) => {
    if (e.source === "resume") setHl(e);
  };
  const isActive = (e: Evidence) => !!hl && hl.line_start === e.line_start && hl.line_end === e.line_end && hl.doc_id === e.doc_id;
  const gapGroups = (["absent", "not_extracted", "ambiguous"] as GapStatus[]).map((s) => ({ s, gaps: d.gaps?.gaps.filter((g) => g.status === s) ?? [] }));

  return (
    <div>
      <PageHeader eyebrow={<Link to="/rankings" className="hover:underline">Rankings /</Link>} title={name}>
        {(["md", "pdf", "json"] as const).map((f) => (
          <a key={f} className="btn" href={api.reportUrl(job.job_id, d.summary.candidate_id, f)} download target="_blank" rel="noreferrer">
            Report .{f}
          </a>
        ))}
      </PageHeader>

      <div className="grid gap-6 xl:grid-cols-[340px_1fr]">
        <div className="space-y-6">
          {ev ? (
            <FlipCard
              className="h-80"
              front={
                <div className="flex h-full flex-col">
                  <div className="flex items-center justify-between">
                    <span className="label">Rank</span>
                    <span className="text-[10px] text-ink-400">click to flip</span>
                  </div>
                  <div className="font-display text-6xl font-bold text-lime">#{ev.rank ?? "-"}</div>
                  <div className="mt-2 font-mono text-4xl tabular-nums">{ev.final_score.toFixed(2)}</div>
                  <div className="mt-auto text-sm leading-snug text-ink-200">{d.report?.headline ?? ev.strengths[0] ?? ""}</div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    <Chip tone={ev.mandatory_met === ev.mandatory_total ? "ok" : "warn"}>
                      mandatory {ev.mandatory_met}/{ev.mandatory_total}
                    </Chip>
                    <Chip>confidence {fmtPct(ev.confidence)}</Chip>
                    {ev.needs_human_review && <Chip tone="warn">needs review</Chip>}
                  </div>
                </div>
              }
              back={
                <div className="flex h-full flex-col">
                  <div className="label mb-3">Criterion breakdown</div>
                  <div className="space-y-2.5">
                    {ev.criteria.map((c) => (
                      <div key={c.criterion}>
                        <div className="flex justify-between text-xs">
                          <span>{CRITERION_LABEL[c.criterion]}</span>
                          <span className="font-mono text-ink-300">
                            {fmtPct(c.raw)} x {fmtPct(c.weight)} = {(c.contribution * 100).toFixed(1)}
                          </span>
                        </div>
                        <Bar value={c.raw} color={CRITERION_COLOR[c.criterion]} height={5} />
                      </div>
                    ))}
                  </div>
                  <div className="mt-auto font-mono text-[11px] text-ink-300">
                    100 x {ev.weighted_sum.toFixed(4)} x {ev.penalty_factor.toFixed(2)} = {ev.final_score.toFixed(2)}
                  </div>
                </div>
              }
            />
          ) : (
            <Empty title="Not evaluated">This candidate is not in the latest ranking yet.</Empty>
          )}

          {p && (
            <Panel title="Profile">
              <div className="space-y-1.5 text-sm">
                {(["email", "phone", "location"] as const).map((k) => p.contact[k] && (
                  <div key={k} className="flex justify-between gap-3">
                    <span className="label">{k}</span>
                    <span className="truncate text-ink-200">{p.contact[k]!.value}</span>
                  </div>
                ))}
                {p.contact.links.map((l, i) => (
                  <div key={i} className="truncate font-mono text-xs text-info">{l.value}</div>
                ))}
                <div className="flex justify-between gap-3 pt-2">
                  <span className="label">Total experience</span>
                  <span>{p.total_experience_months != null ? `${(p.total_experience_months / 12).toFixed(1)} yrs` : "undated"}</span>
                </div>
                <div className="flex justify-between gap-3">
                  <span className="label">Extraction</span>
                  <span className="font-mono text-xs">{p.extraction.method}{p.extraction.llm_model ? ` · ${p.extraction.llm_model}` : ""}</span>
                </div>
              </div>
              {p.extraction.warnings.length > 0 && (
                <div className="mt-3 space-y-1 text-xs text-warn">
                  {p.extraction.warnings.map((w, i) => <div key={i}>! {w}</div>)}
                </div>
              )}
            </Panel>
          )}
        </div>

        <div className="space-y-6">
          {p && (
            <Panel title="Experience timeline">
              {!p.experience.length ? (
                <div className="text-sm text-ink-400">No roles extracted.</div>
              ) : (
                <ol className="relative space-y-4 border-l border-ink-600 pl-5">
                  {p.experience.map((x, i) => {
                    const role = d.experience?.roles.find((r) => r.index === i);
                    return (
                      <li key={i} className="relative">
                        <span className={`absolute -left-[25px] top-1.5 h-2.5 w-2.5 rounded-full ${role?.relevant ? "bg-lime" : "bg-ink-500"}`} />
                        <div className="flex flex-wrap items-baseline gap-2">
                          <span className="font-semibold text-ink-100">{x.title ?? "Untitled role"}</span>
                          <span className="text-sm text-ink-300">{x.company ?? "company not stated"}</span>
                          <span className="font-mono text-xs text-ink-400">
                            {x.start ?? "?"} - {x.is_current ? "present" : x.end ?? "?"}
                            {x.duration_months != null ? ` · ${x.duration_months} mo` : ""}
                          </span>
                          {role && <Chip tone={role.relevant ? "lime" : "neutral"}>relevance {fmtPct(role.relevance)}</Chip>}
                          {x.flags.map((f) => <Chip key={f} tone="warn">{f}</Chip>)}
                        </div>
                        {x.evidence.slice(0, 1).map((e, j) => <EvidenceQuote key={j} e={e} onClick={() => show(e)} active={isActive(e)} />)}
                      </li>
                    );
                  })}
                </ol>
              )}
              <div className="mt-5 grid gap-4 md:grid-cols-3">
                <MiniList title="Education" items={p.education.map((e) => ({ t: [e.degree, e.field_of_study].filter(Boolean).join(", ") || "Degree", s: [e.institution, e.end].filter(Boolean).join(" · "), ev: e.evidence[0] }))} onEv={show} />
                <MiniList title="Projects" items={p.projects.map((x) => ({ t: x.name, s: x.skills_mentioned.slice(0, 4).join(", "), ev: x.evidence[0] }))} onEv={show} />
                <MiniList title="Certifications" items={p.certifications.map((c) => ({ t: c.name, s: [c.issuer, c.date].filter(Boolean).join(" · ") || (c.is_complete ? "" : "issuer/date missing"), ev: c.evidence[0] }))} onEv={show} />
              </div>
            </Panel>
          )}

          <div className="grid gap-6 2xl:grid-cols-[1fr_440px]">
            <Panel title="Skill matches">
              {!d.skills ? (
                <div className="text-sm text-ink-400">No skill matching output.</div>
              ) : (
                <>
                  <div className="mb-3 flex gap-4 text-xs text-ink-300">
                    <span>mandatory coverage <b className="text-ink-100">{fmtPct(d.skills.mandatory_coverage)}</b></span>
                    <span>preferred coverage <b className="text-ink-100">{fmtPct(d.skills.preferred_coverage)}</b></span>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="table-base">
                      <thead>
                        <tr>
                          <th>Requirement</th>
                          <th>Match</th>
                          <th>Credit</th>
                          <th>Evidence</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.skills.matches.map((m) => (
                          <tr key={m.requirement_id}>
                            <td>
                              <div className="text-ink-100">{m.requirement_label}</div>
                              <div className="text-[10px] uppercase tracking-wider text-ink-400">{m.priority}</div>
                            </td>
                            <td>
                              <div className="flex flex-wrap gap-1">
                                <Chip tone={MATCH_TONE[m.match_type]}>{m.match_type}</Chip>
                                {m.evidence_strength !== "none" && <Chip tone={m.evidence_strength === "demonstrated" ? "ok" : "neutral"}>{m.evidence_strength}</Chip>}
                              </div>
                              {m.matched_skill_name && m.match_type !== "exact" && <div className="mt-1 text-[11px] text-ink-400">via {m.matched_skill_name}</div>}
                            </td>
                            <td className="font-mono text-xs">{m.score.toFixed(2)}</td>
                            <td className="max-w-[320px]">
                              {m.evidence.slice(0, 2).map((e, i) => <EvidenceQuote key={i} e={e} onClick={() => show(e)} active={isActive(e)} />)}
                              {!m.evidence.length && <span className="text-xs text-ink-500">{m.rationale}</span>}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </Panel>

            <Panel title={`Document · ${d.document?.file_name ?? ""}`}>
              {!d.document ? (
                <div className="text-sm text-ink-400">Document not parsed.</div>
              ) : (
                <div ref={viewerRef} className="scrollbar-thin max-h-[620px] overflow-auto rounded-lg bg-ink-950 py-2 font-mono text-[11px] leading-relaxed">
                  {d.document.lines.map((l) => {
                    const on = !!hl && l.index >= hl.line_start && l.index <= hl.line_end;
                    return (
                      <div key={l.index} data-line={l.index} className={`grid grid-cols-[3rem_1fr] gap-2 px-2 transition-colors ${on ? "bg-lime/15 text-ink-100" : "text-ink-300"}`}>
                        <span className={`select-none text-right ${on ? "text-lime" : "text-ink-500"}`}>{l.index + 1}</span>
                        <span className="whitespace-pre-wrap break-words">{l.text || " "}</span>
                      </div>
                    );
                  })}
                </div>
              )}
            </Panel>
          </div>

          <Panel title={`Gaps (${d.gaps?.gaps.length ?? 0})`}>
            {!d.gaps?.gaps.length ? (
              <div className="text-sm text-ink-400">No gaps reported.</div>
            ) : (
              <div className="grid gap-4 md:grid-cols-3">
                {gapGroups.map(({ s, gaps }) => (
                  <div key={s}>
                    <div className="label mb-2">{GAP_TITLE[s]} ({gaps.length})</div>
                    <ul className="space-y-2">
                      {gaps.map((g) => (
                        <li key={g.gap_id} className="rounded-lg border border-ink-700 bg-ink-850 p-2.5 text-sm">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <SeverityChip s={g.severity} />
                            <span className="font-mono text-[10px] text-ink-400">{g.category}</span>
                            {g.needs_human_review && <Chip tone="warn">review</Chip>}
                          </div>
                          <div className="mt-1 text-ink-200">{g.message}</div>
                          {g.evidence.slice(0, 1).map((e, i) => <EvidenceQuote key={i} e={e} onClick={() => show(e)} active={isActive(e)} />)}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            )}
          </Panel>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Scoring explanation">
              {!ev ? (
                <div className="text-sm text-ink-400">Not scored.</div>
              ) : (
                <div className="space-y-3 text-sm">
                  {ev.criteria.map((c) => (
                    <div key={c.criterion}>
                      <div className="font-semibold" style={{ color: CRITERION_COLOR[c.criterion] }}>{CRITERION_LABEL[c.criterion]}</div>
                      <div className="text-ink-300">{c.explanation}</div>
                    </div>
                  ))}
                  {ev.mandatory_missing.length > 0 && <div className="text-warn">Missing mandatory: {ev.mandatory_missing.join(", ")}</div>}
                  {ev.tie_break && <div className="text-info">Tie-break: {ev.tie_break}</div>}
                  {ev.review_reasons.length > 0 && (
                    <div>
                      <div className="label mb-1 text-warn">Human review reasons</div>
                      {ev.review_reasons.map((r, i) => <div key={i} className="text-ink-200">- {r}</div>)}
                    </div>
                  )}
                </div>
              )}
            </Panel>
            <Panel title="QA findings">
              {!d.extraction_qa ? (
                <div className="text-sm text-ink-400">No QA report.</div>
              ) : (
                <div>
                  <div className="mb-3 flex gap-2">
                    <Chip tone={d.extraction_qa.passed ? "ok" : "bad"}>{d.extraction_qa.passed ? "passed" : "failed"}</Chip>
                    {d.extraction_qa.correction_requested && <Chip tone="warn">correction requested</Chip>}
                  </div>
                  <ul className="space-y-1.5 text-sm">
                    {d.extraction_qa.checks.map((c, i) => (
                      <li key={i} className="flex gap-2">
                        <span className={c.passed ? "text-ok" : c.severity === "critical" ? "text-bad" : "text-warn"}>{c.passed ? "✓" : "✗"}</span>
                        <div>
                          <span className="font-mono text-xs text-ink-300">{c.name}</span>
                          <div className="text-xs text-ink-400">{c.detail}</div>
                        </div>
                      </li>
                    ))}
                  </ul>
                  {d.extraction_qa.human_review.map((h, i) => <div key={i} className="mt-2 text-xs text-warn">! {h}</div>)}
                </div>
              )}
            </Panel>
          </div>

          {d.report && (
            <Panel title="Report">
              <Markdown text={d.report.markdown} />
              <div className="mt-4 text-[11px] italic text-ink-400">{d.report.disclaimer}</div>
            </Panel>
          )}
        </div>
      </div>
    </div>
  );
}

function MiniList({ title, items, onEv }: { title: string; items: { t: string; s: string; ev?: Evidence }[]; onEv: (e: Evidence) => void }) {
  return (
    <div>
      <div className="label mb-2">{title}</div>
      {!items.length ? (
        <div className="text-xs text-ink-500">none found</div>
      ) : (
        <ul className="space-y-1.5">
          {items.map((it, i) => (
            <li key={i}>
              <button className="text-left" onClick={() => it.ev && onEv(it.ev)} disabled={!it.ev}>
                <div className="text-sm text-ink-100 hover:text-lime">{it.t}</div>
                {it.s && <div className="text-xs text-ink-400">{it.s}</div>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
