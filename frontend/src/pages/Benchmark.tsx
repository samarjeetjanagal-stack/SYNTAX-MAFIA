import { useEffect, useState, type ReactNode } from "react";
import { api, errMsg, fmtDate } from "../api";
import { Empty, ErrorBox, JsonView, Loading, PageHeader, Panel } from "../components/ui";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);

/** Headline metrics: exact paths into bench/results/latest.json "metrics". Missing ones show "not measured". */
const EXPECTED: { path: string; label: string; pct?: boolean; hint?: string }[] = [
  { path: "extraction.overall_field_accuracy", label: "Extraction field accuracy", pct: true, hint: "name, contact, roles, education, certifications" },
  { path: "extraction.skills.f1", label: "Skill extraction F1", pct: true },
  { path: "extraction.demonstrated_skills.f1", label: "Demonstrated-skill F1", pct: true, hint: "skills shown in roles / projects" },
  { path: "job_requirements.mandatory_skills.f1", label: "JD mandatory-skill F1", pct: true },
  { path: "job_requirements.preferred_skills.f1", label: "JD preferred-skill F1", pct: true },
  { path: "skill_matching.strict_exact_or_synonym.f1", label: "Skill matching F1 (exact)", pct: true },
  { path: "skill_matching.lenient_any_non_missing.f1", label: "Skill matching F1 (any)", pct: true, hint: "related / transferable count as a match" },
  { path: "ranking.ndcg@5", label: "nDCG@5", pct: true },
  { path: "ranking.ndcg@10", label: "nDCG@10", pct: true },
  { path: "ranking.spearman", label: "Spearman" },
  { path: "ranking.kendall_tau_b", label: "Kendall τ-b" },
  { path: "ranking.pairwise_accuracy", label: "Pairwise accuracy", pct: true },
  { path: "gaps.overall.f1", label: "Gap detection F1", pct: true },
  { path: "reports.pass_rate", label: "Final QA pass rate", pct: true },
  { path: "runtime.wall_clock_ms", label: "Pipeline wall clock (ms)" },
]

function flatten(o: Obj, prefix = "", out: Record<string, number> = {}): Record<string, number> {
  for (const [k, v] of Object.entries(o)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (typeof v === "number" && isFinite(v)) out[key] = v;
    else if (isObj(v)) flatten(v, key, out);
  }
  return out;
}

export default function Benchmark() {
  const [data, setData] = useState<Obj | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [history, setHistory] = useState<{ run_at: string; dataset: unknown; summary: unknown }[]>([]);

  const load = () => {
    setErr(null);
    api
      .benchmarkLatest()
      .then((d) => setData(d as Obj))
      .catch((e) => setErr(errMsg(e)));
    api
      .benchmarkHistory()
      .then(setHistory)
      .catch(() => setHistory([]));
  };
  useEffect(load, []);

  if (err) return <ErrorBox error={err} onRetry={load} />;
  if (!data) return <Loading label="Loading benchmark" />;

  const available = data.available !== false;
  const metricsSrc = isObj(data.metrics) ? data.metrics : isObj(data.summary) ? data.summary : data;
  const flat = flatten(metricsSrc);
  const findMetric = (k: string): number | undefined => flat[k];
  const shown = new Set(EXPECTED.map((e) => e.path));
  const others = Object.entries(flat).filter(([k]) => !shown.has(k) && !/^(available|version)$/.test(k));
  // failures are grouped by stage in latest.json ({stage: [...]}); older files may hold a flat list
  const failureGroups: [string, unknown[]][] = Array.isArray(data.failures)
    ? [["all", data.failures as unknown[]]]
    : isObj(data.failures)
      ? Object.entries(data.failures).filter((e): e is [string, unknown[]] => Array.isArray(e[1]))
      : [];
  const failures = failureGroups.flatMap(([stage, items]) => items.map((f) => ({ stage, f })));
  const provenance = typeof data.provenance === "string" ? data.provenance : null;
  const dataset = data.dataset;

  return (
    <div>
      <PageHeader eyebrow="Benchmark lab" title="Measured performance">
        <button className="btn" onClick={load}>
          Reload
        </button>
      </PageHeader>

      <div className="mb-6 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
        <b>Dataset provenance:</b> {provenance ?? "synthetic dataset"}
        {!/not organiser ground truth/i.test(provenance ?? "") && (
          <>
            {" "}- <b>not organiser ground truth</b>
          </>
        )}
        . Numbers show how the pipeline behaves on this dataset only.
      </div>

      {!available ? (
        <Empty title="No benchmark results">
          Run the benchmark runner in <code className="font-mono text-lime">bench/</code> to produce <code className="font-mono">bench/results/latest.json</code>.
        </Empty>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap gap-4 text-xs text-ink-300">
            {typeof data.run_at === "string" && <span>run at {fmtDate(data.run_at)}</span>}
            {dataset != null && <span>dataset: {typeof dataset === "string" ? dataset : JSON.stringify(dataset)}</span>}
          </div>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
            {EXPECTED.map((m) => {
              const v = findMetric(m.path);
              return (
                <Metric key={m.path} label={m.label} hint={m.hint}>
                  {v == null ? <span className="text-base font-normal text-ink-500">not measured</span> : m.pct && v <= 1 ? `${(v * 100).toFixed(1)}%` : Number.isInteger(v) ? v : v.toFixed(3)}
                </Metric>
              );
            })}
          </div>
          {others.length > 0 && (
            <Panel title="Other measured values">
              <div className="grid gap-x-8 gap-y-1 font-mono text-xs md:grid-cols-2">
                {others.map(([k, v]) => (
                  <div key={k} className="flex justify-between border-b border-ink-800 py-1">
                    <span className="text-ink-300">{k}</span>
                    <span className="text-ink-100">{Number.isInteger(v) ? v : v.toFixed(4)}</span>
                  </div>
                ))}
              </div>
            </Panel>
          )}
          <Panel title={`Failures (${failures.length})`}>
            {!failures.length ? (
              <div className="text-sm text-ink-400">No failures recorded in this benchmark run.</div>
            ) : (
              <ul className="space-y-2">
                {failures.map(({ stage, f }, i) => (
                  <li key={i} className="rounded-lg border border-bad/30 bg-bad/5 p-2 font-mono text-xs text-ink-200">
                    <span className="mr-2 rounded bg-ink-800 px-1.5 py-0.5 text-[10px] uppercase tracking-wide text-ink-300">{stage}</span>
                    {typeof f === "string" ? f : JSON.stringify(f)}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          {history.length > 0 && (
            <Panel title="History">
              <ul className="space-y-1 text-xs">
                {history.map((h, i) => (
                  <li key={i} className="flex gap-4">
                    <span className="text-ink-400">{fmtDate(h.run_at)}</span>
                    <span className="truncate font-mono text-ink-300">{typeof h.summary === "string" ? h.summary : JSON.stringify(h.summary)}</span>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
          <details className="panel panel-pad">
            <summary className="cursor-pointer text-sm text-ink-300">Raw results JSON</summary>
            <div className="mt-3">
              <JsonView value={data} />
            </div>
          </details>
        </div>
      )}
    </div>
  );
}

function Metric({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="panel panel-pad">
      <div className="label">{label}</div>
      <div className="mt-2 font-display text-2xl font-bold tabular-nums">{children}</div>
      {hint && <div className="mt-1 text-xs text-ink-400">{hint}</div>}
    </div>
  );
}
