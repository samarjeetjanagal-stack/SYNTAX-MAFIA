import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { CRITERIA, CRITERION_COLOR, CRITERION_LABEL, type CandidateEvaluation, type RankingEntry } from "../api";
import { useJob } from "../store";
import { TiltCard } from "../components/three";
import { Chip, Empty, ErrorBox, NeedJob, PageHeader, Panel } from "../components/ui";

export function StackedScore({ ev, height = 10 }: { ev: CandidateEvaluation; height?: number }) {
  return (
    <div className="flex w-full overflow-hidden rounded-full bg-ink-700" style={{ height }} title={`weighted ${(ev.weighted_sum * 100).toFixed(1)} x penalty ${ev.penalty_factor.toFixed(2)} = ${ev.final_score.toFixed(2)}`}>
      {CRITERIA.map((c) => {
        const cs = ev.criteria.find((x) => x.criterion === c);
        if (!cs) return null;
        return <div key={c} style={{ width: `${cs.contribution * ev.penalty_factor * 100}%`, background: CRITERION_COLOR[c] }} title={`${CRITERION_LABEL[c]}: ${(cs.contribution * 100).toFixed(1)} pts`} />;
      })}
    </div>
  );
}

function Delta({ e }: { e: RankingEntry }) {
  if (e.previous_rank == null) return <span className="font-mono text-[10px] text-ink-500">new</span>;
  const d = e.previous_rank - e.rank;
  if (d === 0) return <span className="font-mono text-xs text-ink-400">=</span>;
  return <span className={`font-mono text-xs ${d > 0 ? "text-ok" : "text-bad"}`}>{d > 0 ? `▲${d}` : `▼${-d}`}</span>;
}

export default function Rankings() {
  const { job, jobError } = useJob();
  const [q, setQ] = useState("");
  const [onlyReview, setOnlyReview] = useState(false);
  const [onlyMissing, setOnlyMissing] = useState(false);
  const [cmp, setCmp] = useState<string[]>([]);

  const ranking = job?.ranking ?? null;
  const evals = useMemo(() => new Map((ranking?.evaluations ?? []).map((e) => [e.candidate_id, e])), [ranking]);
  const rows = useMemo(
    () =>
      (ranking?.entries ?? []).filter((e) => {
        const ev = evals.get(e.candidate_id);
        if (q && !e.candidate_name.toLowerCase().includes(q.toLowerCase())) return false;
        if (onlyReview && !ev?.needs_human_review) return false;
        if (onlyMissing && !(ev && ev.mandatory_missing.length > 0)) return false;
        return true;
      }),
    [ranking, evals, q, onlyReview, onlyMissing],
  );

  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;
  if (!ranking)
    return (
      <div>
        <PageHeader eyebrow="Rankings" title="Candidate ranking" />
        <Empty title="No ranking yet">
          Run the evaluation in the <Link className="text-lime underline" to="/execution">Agent execution center</Link>.
        </Empty>
      </div>
    );

  const toggleCmp = (id: string) => setCmp((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c.slice(-1), id]));
  const podium = ranking.entries.slice(0, 3);
  const order = podium.length === 3 ? [podium[1], podium[0], podium[2]] : podium;

  return (
    <div>
      <PageHeader eyebrow="Rankings" title="Candidate ranking">
        <span className="font-mono text-xs text-ink-400">
          job v{ranking.job_version} · config v{ranking.config_version}
        </span>
        {job.stale && <Chip tone="warn">stale - re-run to refresh</Chip>}
      </PageHeader>

      {/* 3D podium */}
      <div className="mb-8 grid items-end gap-5 md:grid-cols-3">
        {order.map((e) => {
          const ev = evals.get(e.candidate_id);
          const h = e.rank === 1 ? "md:h-72" : e.rank === 2 ? "md:h-64" : "md:h-56";
          return (
            <motion.div key={e.candidate_id} initial={{ opacity: 0, y: 30, rotateX: 25 }} animate={{ opacity: 1, y: 0, rotateX: 0 }} transition={{ delay: 0.1 * e.rank, type: "spring", stiffness: 90 }} style={{ perspective: 800 }}>
              <TiltCard className={`h-60 ${h}`}>
                <Link to={`/candidates/${e.candidate_id}`} className="flex h-full flex-col p-5">
                  <div className="flex items-center justify-between">
                    <span className={`font-display text-5xl font-bold ${e.rank === 1 ? "text-lime" : "text-ink-300"}`}>#{e.rank}</span>
                    <Delta e={e} />
                  </div>
                  <div className="mt-auto">
                    <div className="font-display text-xl font-semibold text-ink-100">{e.candidate_name}</div>
                    <div className="mt-1 flex items-baseline gap-2">
                      <span className="font-mono text-3xl tabular-nums">{e.final_score.toFixed(1)}</span>
                      <span className="text-xs text-ink-400">/ 100</span>
                    </div>
                    {ev && (
                      <>
                        <div className="mt-3">
                          <StackedScore ev={ev} />
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          <Chip tone={ev.mandatory_met === ev.mandatory_total ? "ok" : "warn"}>
                            mandatory {ev.mandatory_met}/{ev.mandatory_total}
                          </Chip>
                          {ev.needs_human_review && <Chip tone="warn">needs review</Chip>}
                        </div>
                      </>
                    )}
                  </div>
                </Link>
              </TiltCard>
            </motion.div>
          );
        })}
      </div>

      <AnimatePresence>{cmp.length === 2 && <Compare a={evals.get(cmp[0])} b={evals.get(cmp[1])} onClose={() => setCmp([])} />}</AnimatePresence>

      <Panel
        title={`All candidates (${rows.length}/${ranking.entries.length})`}
        action={
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <input className="input w-48 py-1.5" placeholder="Search name" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search candidates" />
            <label className="flex items-center gap-1.5 text-ink-300">
              <input type="checkbox" checked={onlyReview} onChange={(e) => setOnlyReview(e.target.checked)} className="accent-[#c6f24e]" /> needs review
            </label>
            <label className="flex items-center gap-1.5 text-ink-300">
              <input type="checkbox" checked={onlyMissing} onChange={(e) => setOnlyMissing(e.target.checked)} className="accent-[#c6f24e]" /> missing mandatory
            </label>
          </div>
        }
      >
        <div className="mb-3 flex flex-wrap gap-3 text-[11px] text-ink-300">
          {CRITERIA.map((c) => (
            <span key={c} className="flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-sm" style={{ background: CRITERION_COLOR[c] }} />
              {CRITERION_LABEL[c]}
            </span>
          ))}
          <span className="ml-auto">Select two rows to compare side by side.</span>
        </div>
        <div className="overflow-x-auto">
          <table className="table-base">
            <thead>
              <tr>
                <th className="w-8" />
                <th>Rank</th>
                <th>Δ</th>
                <th>Candidate</th>
                <th className="w-[32%]">Score by criterion contribution</th>
                <th>Score</th>
                <th>Mandatory</th>
                <th>Flags</th>
              </tr>
            </thead>
            <tbody>
              <AnimatePresence initial={false}>
                {rows.map((e) => {
                  const ev = evals.get(e.candidate_id);
                  return (
                    <motion.tr key={e.candidate_id} layout initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className={cmp.includes(e.candidate_id) ? "bg-lime/5" : ""}>
                      <td>
                        <input type="checkbox" checked={cmp.includes(e.candidate_id)} onChange={() => toggleCmp(e.candidate_id)} aria-label={`Compare ${e.candidate_name}`} className="accent-[#c6f24e]" />
                      </td>
                      <td className="font-mono">#{e.rank}</td>
                      <td>
                        <Delta e={e} />
                      </td>
                      <td>
                        <Link className="text-ink-100 hover:text-lime" to={`/candidates/${e.candidate_id}`}>
                          {e.candidate_name}
                        </Link>
                      </td>
                      <td>{ev ? <StackedScore ev={ev} /> : <span className="text-xs text-ink-500">no evaluation</span>}</td>
                      <td className="font-mono tabular-nums">{e.final_score.toFixed(2)}</td>
                      <td>{ev && <span className={`font-mono text-xs ${ev.mandatory_met < ev.mandatory_total ? "text-warn" : "text-ok"}`}>{ev.mandatory_met}/{ev.mandatory_total}</span>}</td>
                      <td>
                        <div className="flex flex-wrap gap-1">
                          {ev?.needs_human_review && (
                            <Chip tone="warn" title={ev.review_reasons.join("; ")}>
                              review
                            </Chip>
                          )}
                          {ev && ev.weaknesses.length > 0 && <Chip title={ev.weaknesses.join("; ")}>{ev.weaknesses.length} warnings</Chip>}
                          {ev?.tie_break && <Chip tone="info" title={ev.tie_break}>tie-break</Chip>}
                        </div>
                      </td>
                    </motion.tr>
                  );
                })}
              </AnimatePresence>
            </tbody>
          </table>
        </div>
        <div className="mt-3 text-[11px] text-ink-400">Tie-break policy: {ranking.tie_break_policy}</div>
      </Panel>
    </div>
  );
}

function Compare({ a, b, onClose }: { a?: CandidateEvaluation; b?: CandidateEvaluation; onClose: () => void }) {
  if (!a || !b) return null;
  return (
    <motion.div initial={{ opacity: 0, y: -10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -10 }} className="mb-6">
      <Panel title="Side-by-side comparison" action={<button className="btn-ghost" onClick={onClose}>close</button>}>
        <div className="grid gap-x-6 md:grid-cols-[180px_1fr_1fr]">
          <div />
          {[a, b].map((e) => (
            <div key={e.candidate_id} className="mb-3">
              <div className="font-display text-lg font-semibold">{e.candidate_name}</div>
              <div className="font-mono text-2xl">{e.final_score.toFixed(2)}</div>
            </div>
          ))}
          {CRITERIA.map((c) => (
            <Row key={c} label={CRITERION_LABEL[c]} color={CRITERION_COLOR[c]} va={a.criteria.find((x) => x.criterion === c)?.raw ?? 0} vb={b.criteria.find((x) => x.criterion === c)?.raw ?? 0} />
          ))}
          <div className="py-2 text-xs text-ink-300">Mandatory met</div>
          <div className="py-2 font-mono text-sm">{a.mandatory_met}/{a.mandatory_total}</div>
          <div className="py-2 font-mono text-sm">{b.mandatory_met}/{b.mandatory_total}</div>
          <div className="py-2 text-xs text-ink-300">Penalty factor</div>
          <div className="py-2 font-mono text-sm">{a.penalty_factor.toFixed(2)}</div>
          <div className="py-2 font-mono text-sm">{b.penalty_factor.toFixed(2)}</div>
          <div className="py-2 text-xs text-ink-300">Missing mandatory</div>
          <div className="py-2 text-xs text-warn">{a.mandatory_missing.join(", ") || "-"}</div>
          <div className="py-2 text-xs text-warn">{b.mandatory_missing.join(", ") || "-"}</div>
          <div className="py-2 text-xs text-ink-300">Strengths</div>
          <ul className="py-2 text-xs text-ink-200">{a.strengths.slice(0, 4).map((s, i) => <li key={i}>+ {s}</li>)}</ul>
          <ul className="py-2 text-xs text-ink-200">{b.strengths.slice(0, 4).map((s, i) => <li key={i}>+ {s}</li>)}</ul>
        </div>
      </Panel>
    </motion.div>
  );
}

function Row({ label, color, va, vb }: { label: string; color: string; va: number; vb: number }) {
  return (
    <>
      <div className="py-2 text-xs text-ink-300">{label}</div>
      {[va, vb].map((v, i) => (
        <div key={i} className="flex items-center gap-2 py-2">
          <div className="h-2 flex-1 overflow-hidden rounded-full bg-ink-700">
            <div className="h-full" style={{ width: `${v * 100}%`, background: color, opacity: v >= (i === 0 ? vb : va) ? 1 : 0.5 }} />
          </div>
          <span className="w-10 text-right font-mono text-xs">{(v * 100).toFixed(0)}</span>
        </div>
      ))}
    </>
  );
}
