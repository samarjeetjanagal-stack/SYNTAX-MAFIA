import { useEffect, useState, type ReactNode } from "react";
import { api, errMsg, fmtDate } from "../api";
import { Empty, ErrorBox, JsonView, Loading, PageHeader, Panel } from "../components/ui";

type Obj = Record<string, unknown>;
const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);

/** Metrics we expect a benchmark to report; any not present is shown as "not measured". */
const EXPECTED: { key: string; label: string; pct?: boolean }[] = [
  { key: "skill_extraction_f1", label: "Skill extraction F1", pct: true },
  { key: "skill_extraction_precision", label: "Skill extraction precision", pct: true },
  { key: "skill_extraction_recall", label: "Skill extraction recall", pct: true },
  { key: "requirement_extraction_f1", label: "Requirement extraction F1", pct: true },
  { key: "experience_months_mae", label: "Experience months MAE" },
  { key: "ndcg_at_5", label: "nDCG@5", pct: true },
  { key: "spearman", label: "Spearman rank correlation" },
  { key: "top3_precision", label: "Top-3 precision", pct: true },
  { key: "gap_detection_accuracy", label: "Gap detection accuracy", pct: true },
  { key: "evidence_validity", label: "Evidence validity", pct: true },
  { key: "mean_run_ms", label: "Mean run time (ms)" },
];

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
  const findMetric = (k: string): number | undefined => {
    if (k in flat) return flat[k];
    const hit = Object.keys(flat).find((x) => x.endsWith(`.${k}`));
    return hit ? flat[hit] : undefined;
  };
  const expectedKeys = new Set(EXPECTED.map((e) => e.key));
  const others = Object.entries(flat).filter(([k]) => !expectedKeys.has(k.split(".").pop()!) && !/^(available|version)$/.test(k));
  const failures = Array.isArray(data.failures) ? (data.failures as unknown[]) : [];
  const dataset = data.dataset;

  return (
    <div>
      <PageHeader eyebrow="Benchmark lab" title="Measured performance">
        <button className="btn" onClick={load}>
          Reload
        </button>
      </PageHeader>

      <div className="mb-6 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
        <b>Dataset provenance:</b> synthetic, hand-labelled resumes and job descriptions built by the team - <b>not organiser ground truth</b>. Numbers show how the
        pipeline behaves on this dataset only.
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
              const v = findMetric(m.key);
              return (
                <Metric key={m.key} label={m.label}>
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
                {failures.map((f, i) => (
                  <li key={i} className="rounded-lg border border-bad/30 bg-bad/5 p-2 font-mono text-xs text-ink-200">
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

function Metric({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="panel panel-pad">
      <div className="label">{label}</div>
      <div className="mt-2 font-display text-2xl font-bold tabular-nums">{children}</div>
    </div>
  );
}
