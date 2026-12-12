import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { LayoutGroup, motion } from "framer-motion";
import { api, errMsg, fmtDate, type RankingCompare, type RankingVersion } from "../api";
import { useJob } from "../store";
import { Empty, ErrorBox, JsonView, Loading, NeedJob, PageHeader, Panel } from "../components/ui";

export default function DynamicEval() {
  const { job, jobError } = useJob();
  const [versions, setVersions] = useState<RankingVersion[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [a, setA] = useState<string>("");
  const [b, setB] = useState<string>("");
  const [cmp, setCmp] = useState<RankingCompare | null>(null);
  const [cmpErr, setCmpErr] = useState<string | null>(null);
  const [showB, setShowB] = useState(true);

  useEffect(() => {
    if (!job) return;
    setVersions(null);
    setCmp(null);
    api
      .listRankings(job.job_id)
      .then((v) => {
        setVersions(v);
        setErr(null);
        setB(v[0]?.ranking_id ?? "");
        setA(v[1]?.ranking_id ?? v[0]?.ranking_id ?? "");
      })
      .catch((e) => setErr(errMsg(e)));
  }, [job?.job_id, job?.ranking?.ranking_id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!job || !a || !b || a === b) {
      setCmp(null);
      return;
    }
    let off = false;
    api
      .compareRankings(job.job_id, a, b)
      .then((c) => {
        if (!off) {
          setCmp(c);
          setCmpErr(null);
        }
      })
      .catch((e) => !off && setCmpErr(errMsg(e)));
    return () => {
      off = true;
    };
  }, [job, a, b]);

  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;

  const label = (v: RankingVersion) => `job v${v.job_version} · config v${v.config_version} · ${fmtDate(v.created_at)}`;
  const va = versions?.find((v) => v.ranking_id === a);
  const vb = versions?.find((v) => v.ranking_id === b);
  const shown = showB ? vb : va;

  return (
    <div>
      <PageHeader eyebrow="Dynamic evaluation" title="Ranking versions" />
      {err && <ErrorBox error={err} />}
      {!versions ? (
        !err && <Loading label="Loading ranking history" />
      ) : versions.length < 1 ? (
        <Empty title="No rankings yet">
          <Link className="text-lime underline" to="/execution">Run the evaluation</Link>, then change weights or requirements in the job workspace and re-run to compare versions.
        </Empty>
      ) : (
        <div className="space-y-6">
          <Panel title={`History (${versions.length})`}>
            <ol className="flex gap-3 overflow-x-auto pb-1">
              {versions.map((v, i) => (
                <li key={v.ranking_id} className={`min-w-[220px] rounded-xl border p-3 text-xs ${v.ranking_id === a || v.ranking_id === b ? "border-lime/50 bg-lime/5" : "border-ink-700 bg-ink-850"}`}>
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-ink-400">{i === 0 ? "latest" : `-${i}`}</span>
                    <span className="font-mono text-ink-500">{v.ranking_id.slice(0, 8)}</span>
                  </div>
                  <div className="mt-1 text-ink-100">job v{v.job_version} · config v{v.config_version}</div>
                  <div className="text-ink-400">{fmtDate(v.created_at)}</div>
                  <div className="mt-1 truncate text-ink-300">#1 {v.entries[0]?.candidate_name ?? "-"}</div>
                </li>
              ))}
            </ol>
          </Panel>

          {versions.length < 2 ? (
            <Empty title="Only one ranking version">Change the scoring config or requirements and re-run to see rank movement.</Empty>
          ) : (
            <>
              <div className="grid gap-4 md:grid-cols-2">
                {(
                  [
                    ["A (before)", a, setA],
                    ["B (after)", b, setB],
                  ] as const
                ).map(([l, val, set]) => (
                  <div key={l}>
                    <label className="label">{l}</label>
                    <select className="input mt-1" value={val} onChange={(e) => set(e.target.value)}>
                      {versions.map((v) => (
                        <option key={v.ranking_id} value={v.ranking_id}>
                          {label(v)}
                        </option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
              {cmpErr && <ErrorBox error={cmpErr} />}
              {a === b && <div className="text-sm text-ink-400">Pick two different versions.</div>}

              {cmp && (
                <div className="grid gap-6 xl:grid-cols-[1fr_1fr]">
                  <Panel title="Rank movement (A → B)">
                    <table className="table-base">
                      <thead>
                        <tr>
                          <th>Candidate</th>
                          <th>A</th>
                          <th>B</th>
                          <th>Move</th>
                          <th>Score Δ</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cmp.rows.map((r, i) => {
                          const d = r.rank_a != null && r.rank_b != null ? r.rank_a - r.rank_b : null;
                          return (
                            <tr key={r.candidate_id}>
                              <td>{r.name}</td>
                              <td className="font-mono">{r.rank_a ?? "-"}</td>
                              <td className="font-mono">{r.rank_b ?? "-"}</td>
                              <td>
                                {d == null ? (
                                  <span className="text-xs text-ink-500">{r.rank_a == null ? "added" : "removed"}</span>
                                ) : d === 0 ? (
                                  <span className="text-ink-400">=</span>
                                ) : (
                                  <motion.span initial={{ y: d > 0 ? 8 : -8, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ delay: i * 0.04 }} className={`inline-block font-mono text-sm ${d > 0 ? "text-ok" : "text-bad"}`}>
                                    {d > 0 ? `▲ ${d}` : `▼ ${-d}`}
                                  </motion.span>
                                )}
                              </td>
                              <td className={`font-mono text-xs ${(r.score_delta ?? 0) > 0 ? "text-ok" : (r.score_delta ?? 0) < 0 ? "text-bad" : "text-ink-400"}`}>
                                {r.score_delta == null ? "-" : `${r.score_delta > 0 ? "+" : ""}${r.score_delta.toFixed(2)}`}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </Panel>
                  <Panel
                    title="Order animation"
                    action={
                      <div className="flex gap-1">
                        <button className={showB ? "btn-ghost" : "btn-ghost bg-ink-800 text-ink-100"} onClick={() => setShowB(false)}>
                          show A
                        </button>
                        <button className={showB ? "btn-ghost bg-ink-800 text-ink-100" : "btn-ghost"} onClick={() => setShowB(true)}>
                          show B
                        </button>
                      </div>
                    }
                  >
                    <LayoutGroup>
                      <ol className="space-y-1.5">
                        {shown?.entries.map((e) => (
                          <motion.li key={e.candidate_id} layout transition={{ type: "spring", stiffness: 220, damping: 26 }} className="flex items-center gap-3 rounded-lg border border-ink-700 bg-ink-850 px-3 py-2">
                            <span className="w-8 font-mono text-xs text-ink-400">#{e.rank}</span>
                            <span className="flex-1 text-sm">{e.candidate_name}</span>
                            <span className="font-mono text-xs">{e.final_score.toFixed(2)}</span>
                          </motion.li>
                        ))}
                      </ol>
                    </LayoutGroup>
                    <div className="mt-2 text-[11px] text-ink-400">Toggle A / B to watch candidates move to their new positions.</div>
                  </Panel>
                  <Panel title="Config diff">
                    <Diff value={cmp.config_diff} />
                  </Panel>
                  <Panel title="Job diff">
                    <Diff value={cmp.job_diff} />
                  </Panel>
                </div>
              )}
              {va && vb && !cmp && !cmpErr && a !== b && <Loading label="Comparing" />}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Diff({ value }: { value: unknown }) {
  if (value == null || (typeof value === "object" && Object.keys(value as object).length === 0)) return <div className="text-sm text-ink-400">No differences.</div>;
  if (typeof value === "object" && !Array.isArray(value)) {
    const entries = Object.entries(value as Record<string, unknown>);
    const simple = entries.every(([, v]) => v && typeof v === "object" && ("a" in (v as object) || "before" in (v as object)));
    if (simple)
      return (
        <table className="table-base">
          <thead>
            <tr>
              <th>Field</th>
              <th>A</th>
              <th>B</th>
            </tr>
          </thead>
          <tbody>
            {entries.map(([k, v]) => {
              const o = v as Record<string, unknown>;
              const before = "a" in o ? o.a : o.before;
              const after = "b" in o ? o.b : o.after;
              return (
                <tr key={k}>
                  <td className="font-mono text-xs">{k}</td>
                  <td className="font-mono text-xs text-bad">{fmt(before)}</td>
                  <td className="font-mono text-xs text-ok">{fmt(after)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      );
  }
  return <JsonView value={value} />;
}
const fmt = (v: unknown) => (typeof v === "object" ? JSON.stringify(v) : String(v));
