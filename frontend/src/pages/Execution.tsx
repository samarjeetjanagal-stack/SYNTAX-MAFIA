import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { motion } from "framer-motion";
import { AGENT_NAMES, api, errMsg, fmtDate, fmtMs, type AgentMessage, type RunEvent, type RunSummary, type TaskRecord, type TaskStatus } from "../api";
import { useJob } from "../store";
import { Chip, Empty, ErrorBox, JsonView, NeedJob, PageHeader, Panel, RunStatusChip, STATUS_COLOR, StatusDot } from "../components/ui";

const TERMINAL = new Set(["succeeded", "partial", "failed"]);

const AGENT_SHORT: Record<string, { code: string; label: string }> = {
  resume_intelligence: { code: "A", label: "Resume intelligence" },
  job_intelligence: { code: "B", label: "Job intelligence" },
  skill_matching: { code: "C", label: "Skill matching" },
  experience_qualification: { code: "D", label: "Experience" },
  gap_detection: { code: "E", label: "Gap detection" },
  candidate_ranking: { code: "F", label: "Ranking" },
  evaluation_report: { code: "G", label: "Reports" },
  quality_assurance: { code: "H", label: "Quality assurance" },
};

type ColumnKey = "AB" | "H1" | "CD" | "E" | "F" | "G" | "H2";
const COLUMNS: { key: ColumnKey; title: string }[] = [
  { key: "AB", title: "A / B · intake" },
  { key: "H1", title: "H1 · extraction QA" },
  { key: "CD", title: "C | D · match & assess" },
  { key: "E", title: "E · gaps" },
  { key: "F", title: "F · ranking" },
  { key: "G", title: "G · reports" },
  { key: "H2", title: "H2 · final QA" },
];

function columnOf(t: TaskRecord): ColumnKey {
  switch (t.agent) {
    case "resume_intelligence":
    case "job_intelligence":
      return "AB";
    case "skill_matching":
    case "experience_qualification":
      return "CD";
    case "gap_detection":
      return "E";
    case "candidate_ranking":
      return "F";
    case "evaluation_report":
      return "G";
    case "quality_assurance":
      return t.candidate_id || /extraction|h1/i.test(t.task_id) ? "H1" : "H2";
    default:
      return "H2";
  }
}

export default function Execution() {
  const { job, jobError, activeRunId, setActiveRunId, refreshJob } = useJob();
  const runId = activeRunId ?? job?.latest_run?.run_id ?? null;
  const [run, setRun] = useState<RunSummary | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [messages, setMessages] = useState<AgentMessage[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [transport, setTransport] = useState<"idle" | "sse" | "polling">("idle");
  const [selected, setSelected] = useState<string | null>(null);
  const [output, setOutput] = useState<{ id: string; data?: unknown; error?: string } | null>(null);
  const lastSeq = useRef(-1);
  const refreshTimer = useRef<number | null>(null);

  const names = useMemo(() => {
    const m = new Map<string, string>();
    job?.candidates.forEach((c) => m.set(c.candidate_id, c.name ?? c.file_name));
    return m;
  }, [job]);

  const addEvents = useCallback((evs: RunEvent[]) => {
    if (!evs.length) return;
    setEvents((cur) => {
      const seen = new Set(cur.map((e) => e.seq));
      const merged = cur.concat(evs.filter((e) => !seen.has(e.seq)));
      merged.sort((a, b) => a.seq - b.seq);
      lastSeq.current = merged.length ? merged[merged.length - 1].seq : -1;
      return merged;
    });
  }, []);

  const loadMessages = useCallback(async (id: string) => {
    try {
      setMessages(await api.getMessages(id));
    } catch {
      /* message log is optional */
    }
  }, []);

  // Live tracking: SSE first, polling fallback.
  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    let es: EventSource | null = null;
    let poll: number | null = null;
    setEvents([]);
    setMessages([]);
    lastSeq.current = -1;

    const fetchRun = async () => {
      try {
        const r = await api.getRun(runId);
        if (cancelled) return null;
        setRun(r);
        setErr(null);
        return r;
      } catch (e) {
        if (!cancelled) setErr(errMsg(e));
        return null;
      }
    };
    const scheduleRefresh = () => {
      if (refreshTimer.current) return;
      refreshTimer.current = window.setTimeout(() => {
        refreshTimer.current = null;
        void fetchRun();
      }, 350);
    };
    const finish = async () => {
      es?.close();
      if (poll) window.clearInterval(poll);
      setTransport("idle");
      await fetchRun();
      void loadMessages(runId);
      void refreshJob();
    };
    const startPolling = () => {
      setTransport("polling");
      poll = window.setInterval(async () => {
        const r = await fetchRun();
        try {
          addEvents(await api.getEvents(runId, lastSeq.current));
        } catch {
          /* keep polling */
        }
        if (r && TERMINAL.has(r.status)) void finish();
      }, 1500);
    };

    (async () => {
      const r = await fetchRun();
      try {
        addEvents(await api.getEvents(runId, -1));
      } catch {
        /* events optional */
      }
      if (cancelled || !r) return;
      if (TERMINAL.has(r.status)) {
        void loadMessages(runId);
        return;
      }
      if (typeof EventSource === "undefined") return startPolling();
      es = new EventSource(api.streamUrl(runId));
      setTransport("sse");
      es.onmessage = (m) => {
        try {
          const ev = JSON.parse(m.data) as RunEvent;
          addEvents([ev]);
          if (ev.type === "run_finished") void finish();
          else scheduleRefresh();
        } catch {
          /* ignore malformed frame */
        }
      };
      es.onerror = () => {
        es?.close();
        es = null;
        if (!cancelled) startPolling();
      };
    })();

    return () => {
      cancelled = true;
      es?.close();
      if (poll) window.clearInterval(poll);
      if (refreshTimer.current) window.clearTimeout(refreshTimer.current);
      refreshTimer.current = null;
    };
  }, [runId, addEvents, loadMessages, refreshJob]);

  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;

  const start = async () => {
    setStarting(true);
    setErr(null);
    try {
      const r = await api.startRun(job.job_id, "auto");
      setRun(r);
      setSelected(null);
      setOutput(null);
      setActiveRunId(r.run_id);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setStarting(false);
    }
  };

  const inspect = async (t: TaskRecord) => {
    setSelected(t.task_id);
    if (!run) return;
    setOutput({ id: t.task_id });
    try {
      const data = await api.getTaskOutput(run.run_id, t.task_id);
      setOutput({ id: t.task_id, data });
    } catch (e) {
      setOutput({ id: t.task_id, error: errMsg(e) });
    }
  };

  const tasks = run?.tasks ?? [];
  const counts = tasks.reduce<Record<string, number>>((m, t) => ((m[t.status] = (m[t.status] ?? 0) + 1), m), {});
  const active = run && !TERMINAL.has(run.status);
  const selTask = tasks.find((t) => t.task_id === selected) ?? null;

  return (
    <div>
      <PageHeader eyebrow="Agent execution center" title="Orchestrated evaluation">
        {run && <RunStatusChip status={run.status} />}
        {transport !== "idle" && <Chip tone="info">{transport === "sse" ? "live stream" : "polling"}</Chip>}
        <button className="btn-primary" onClick={start} disabled={starting || !!active || !job.candidates.length}>
          {starting ? "Starting..." : active ? "Run in progress" : "Run evaluation"}
        </button>
      </PageHeader>

      {!job.candidates.length && <div className="mb-4 text-sm text-ink-300">Upload resumes before running the evaluation.</div>}
      {err && <div className="mb-4"><ErrorBox error={err} /></div>}

      {!run ? (
        <Empty title="No run yet">Press "Run evaluation" to launch the agents. Task states shown here come only from the backend.</Empty>
      ) : (
        <div className="space-y-6">
          <div className="grid gap-6 xl:grid-cols-[420px_1fr]">
            <Panel title="Agent constellation">
              <Constellation tasks={tasks} />
              <div className="mt-2 text-[11px] text-ink-400">Glow = share of that agent's tasks finished (succeeded or cached). Pulse = tasks running now. Rotation is decorative only.</div>
            </Panel>
            <Panel title="Run">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm md:grid-cols-4">
                <Field k="Run id" v={<span className="font-mono text-xs">{run.run_id}</span>} />
                <Field k="Kind" v={run.kind} />
                <Field k="Versions" v={`job v${run.job_version} · config v${run.config_version}`} />
                <Field k="Duration" v={run.duration_ms != null ? fmtMs(run.duration_ms) : active ? "running" : "-"} />
                <Field k="Started" v={fmtDate(run.created_at)} />
                <Field k="Finished" v={fmtDate(run.finished_at)} />
                <Field k="Candidates" v={run.candidate_ids.length} />
                <Field k="LLM" v={run.llm && Object.keys(run.llm).length ? String(run.llm.model ?? run.llm.provider ?? "configured") : "none (deterministic)"} />
              </dl>
              <div className="mt-5 flex flex-wrap gap-2">
                {(["pending", "running", "succeeded", "cached", "failed", "skipped"] as TaskStatus[]).map((s) => (
                  <span key={s} className="chip border-ink-600 bg-ink-850 text-ink-200">
                    <StatusDot status={s} /> {s} <span className="font-mono text-ink-100">{counts[s] ?? 0}</span>
                  </span>
                ))}
              </div>
              <div className="mt-4 flex h-2 overflow-hidden rounded-full bg-ink-700" aria-label="Task status distribution">
                {tasks.length > 0 &&
                  (["succeeded", "cached", "running", "failed", "skipped"] as TaskStatus[]).map((s) => (
                    <div key={s} style={{ width: `${((counts[s] ?? 0) / tasks.length) * 100}%`, background: STATUS_COLOR[s] }} />
                  ))}
              </div>
              {run.stats && Object.keys(run.stats).length > 0 && (
                <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-ink-300">
                  {Object.entries(run.stats).map(([k, v]) => (
                    <span key={k}>
                      {k}: <span className="text-ink-100">{typeof v === "object" ? JSON.stringify(v) : String(v)}</span>
                    </span>
                  ))}
                </div>
              )}
            </Panel>
          </div>

          <Panel title={`Task DAG (${tasks.length} tasks)`}>
            {!tasks.length ? (
              <div className="text-sm text-ink-400">The orchestrator has not reported tasks yet.</div>
            ) : (
              <div className="scrollbar-thin flex gap-3 overflow-x-auto pb-2">
                {COLUMNS.map((col, ci) => {
                  const ts = tasks.filter((t) => columnOf(t) === col.key);
                  return (
                    <div key={col.key} className="flex w-52 shrink-0 flex-col">
                      <div className="label mb-2 flex items-center gap-2">
                        {col.title}
                        {ci < COLUMNS.length - 1 && <span className="ml-auto text-ink-500">→</span>}
                      </div>
                      <div className="space-y-1.5">
                        {!ts.length && <div className="rounded-lg border border-dashed border-ink-700 px-2 py-3 text-center text-[11px] text-ink-500">no tasks</div>}
                        {ts.map((t) => (
                          <TaskNode key={t.task_id} t={t} name={t.candidate_id ? names.get(t.candidate_id) : undefined} selected={selected === t.task_id} onClick={() => inspect(t)} />
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </Panel>

          <div className="grid gap-6 xl:grid-cols-2">
            <Panel title="Task inspector">
              {!selTask ? (
                <div className="text-sm text-ink-400">Click a task in the DAG to inspect its record and output.</div>
              ) : (
                <div>
                  <div className="mb-3 flex flex-wrap items-center gap-2">
                    <StatusDot status={selTask.status} />
                    <span className="font-mono text-xs">{selTask.task_id}</span>
                    <Chip>{selTask.agent}</Chip>
                    <Chip>attempts {selTask.attempts}</Chip>
                    <Chip>{fmtMs(selTask.duration_ms)}</Chip>
                  </div>
                  {selTask.depends_on.length > 0 && <div className="mb-2 text-xs text-ink-300">depends on: {selTask.depends_on.join(", ")}</div>}
                  {selTask.summary && <div className="mb-2 text-sm text-ink-100">{selTask.summary}</div>}
                  {selTask.error && <div className="mb-2 rounded bg-bad/10 px-2 py-1 font-mono text-xs text-bad">{selTask.error}</div>}
                  {output?.id === selTask.task_id &&
                    (output.error ? (
                      <div className="text-xs text-ink-400">Output unavailable: {output.error}</div>
                    ) : output.data === undefined ? (
                      <div className="text-xs text-ink-400">Loading output...</div>
                    ) : (
                      <JsonView value={output.data} />
                    ))}
                </div>
              )}
            </Panel>
            <Panel title={`Event timeline (${events.length})`}>
              <ol className="scrollbar-thin max-h-[480px] space-y-1 overflow-y-auto pr-1">
                {events
                  .slice()
                  .reverse()
                  .slice(0, 200)
                  .map((e) => (
                    <motion.li key={e.seq} layout="position" initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} className="grid grid-cols-[2.5rem_7.5rem_1fr] gap-2 border-l border-ink-700 pl-2 text-xs">
                      <span className="font-mono text-ink-500">#{e.seq}</span>
                      <span className={`font-mono ${e.type.includes("failed") ? "text-bad" : e.type.includes("succeeded") || e.type === "run_finished" ? "text-ok" : e.type.includes("cached") ? "text-info" : e.type === "qa_correction" || e.type === "task_retry" ? "text-warn" : "text-ink-300"}`}>{e.type}</span>
                      <span className="truncate text-ink-200" title={e.detail ?? undefined}>
                        {e.task_id && <span className="font-mono text-ink-400">{e.task_id} </span>}
                        {e.detail}
                      </span>
                    </motion.li>
                  ))}
                {!events.length && <li className="text-sm text-ink-400">No events received.</li>}
              </ol>
            </Panel>
          </div>

          <Panel title={`Agent messages (${messages.length})`} action={<button className="btn-ghost" onClick={() => loadMessages(run.run_id)}>refresh</button>}>
            {!messages.length ? (
              <div className="text-sm text-ink-400">{active ? "Messages load when the run finishes (or press refresh)." : "No messages recorded."}</div>
            ) : (
              <div className="scrollbar-thin max-h-[420px] overflow-auto">
                <table className="table-base">
                  <thead>
                    <tr>
                      <th>Time</th>
                      <th>Kind</th>
                      <th>Route</th>
                      <th>Task</th>
                      <th>Payload</th>
                    </tr>
                  </thead>
                  <tbody>
                    {messages.map((m) => (
                      <tr key={m.message_id}>
                        <td className="whitespace-nowrap font-mono text-[11px] text-ink-400">{fmtDate(m.created_at)}</td>
                        <td>
                          <Chip tone={m.kind === "error" ? "bad" : m.kind === "qa_feedback" || m.kind === "correction" ? "warn" : m.kind === "result" ? "ok" : "neutral"}>{m.kind}</Chip>
                        </td>
                        <td className="whitespace-nowrap text-xs">
                          {m.sender} <span className="text-lime">→</span> {m.recipient}
                        </td>
                        <td className="font-mono text-[11px] text-ink-300">{m.task_id}</td>
                        <td className="font-mono text-[11px] text-ink-300">{m.payload_type}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>
      )}
    </div>
  );
}

function Field({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div>
      <dt className="label">{k}</dt>
      <dd className="mt-1 text-ink-100">{v}</dd>
    </div>
  );
}

function TaskNode({ t, name, selected, onClick }: { t: TaskRecord; name?: string; selected: boolean; onClick: () => void }) {
  const color = STATUS_COLOR[t.status];
  return (
    <button
      onClick={onClick}
      className={`block w-full rounded-lg border px-2.5 py-2 text-left transition ${selected ? "border-lime bg-ink-800" : "border-ink-700 bg-ink-850 hover:border-ink-500"}`}
      style={{ boxShadow: t.status === "running" ? `0 0 0 1px ${color}55, 0 0 18px -6px ${color}` : undefined }}
    >
      <div className="flex items-center gap-1.5">
        <StatusDot status={t.status} />
        <span className="font-mono text-[10px] text-ink-300">{AGENT_SHORT[t.agent]?.code ?? "?"}</span>
        <span className="truncate text-xs text-ink-100">{name ?? AGENT_SHORT[t.agent]?.label ?? t.agent}</span>
      </div>
      <div className="mt-1 flex items-center gap-2 font-mono text-[10px] text-ink-400">
        <span style={{ color }}>{t.status}</span>
        <span>{fmtMs(t.duration_ms)}</span>
        {t.attempts > 1 && <span className="text-warn">x{t.attempts}</span>}
      </div>
      {t.summary && <div className="mt-1 line-clamp-2 text-[11px] leading-snug text-ink-300">{t.summary}</div>}
      {t.error && <div className="mt-1 line-clamp-2 text-[11px] text-bad">{t.error}</div>}
    </button>
  );
}

/** CSS-3D ring of the eight agents. Brightness and pulse are derived only from reported task statuses. */
function Constellation({ tasks }: { tasks: TaskRecord[] }) {
  const R = 135;
  const stats = AGENT_NAMES.map((a) => {
    const ts = tasks.filter((t) => t.agent === a);
    const done = ts.filter((t) => t.status === "succeeded" || t.status === "cached").length;
    const running = ts.filter((t) => t.status === "running").length;
    const failed = ts.filter((t) => t.status === "failed").length;
    return { agent: a, total: ts.length, done, running, failed };
  });
  return (
    <div className="relative mx-auto h-[300px] w-full overflow-hidden" style={{ perspective: 900 }} aria-label="Agent constellation">
      <div className="absolute left-1/2 top-1/2 h-0 w-0" style={{ transformStyle: "preserve-3d" }}>
        <div className="constellation-spin" style={{ transformStyle: "preserve-3d" }}>
          {/* orbit ring */}
          <div className="absolute rounded-full border border-ink-600" style={{ width: R * 2, height: R * 2, left: -R, top: -R, transform: "rotateX(90deg)" }} />
          {/* core: orchestrator */}
          <div className="absolute flex h-14 w-14 items-center justify-center rounded-full border border-lime/50 bg-ink-850 font-mono text-[9px] uppercase tracking-wider text-lime" style={{ left: -28, top: -28 }}>
            orch
          </div>
          {stats.map((s, i) => {
            const angle = (360 / stats.length) * i;
            const frac = s.total ? s.done / s.total : 0;
            const glow = s.failed ? "#f87171" : "#c6f24e";
            const meta = AGENT_SHORT[s.agent];
            return (
              <div key={s.agent} className="absolute" style={{ transform: `rotateY(${angle}deg) translateZ(${R}px)`, transformStyle: "preserve-3d" }}>
                <div style={{ transform: `rotateY(${-angle}deg)`, transformStyle: "preserve-3d" }}>
                  <div className="constellation-counter" style={{ transformStyle: "preserve-3d" }}>
                    <div
                      className={`-ml-11 -mt-9 flex w-[5.5rem] flex-col items-center rounded-xl border bg-ink-900/95 px-2 py-1.5 text-center ${s.running ? "animate-pulse" : ""}`}
                      style={{
                        borderColor: s.total ? `${glow}${Math.round(40 + frac * 200).toString(16).padStart(2, "0")}` : "#2a3240",
                        boxShadow: s.total ? `0 0 ${8 + frac * 26}px -4px ${glow}${Math.round(frac * 200).toString(16).padStart(2, "0")}` : undefined,
                      }}
                      title={`${meta.label}: ${s.done}/${s.total} done, ${s.running} running, ${s.failed} failed`}
                    >
                      <span className="font-display text-base font-bold" style={{ color: s.total ? (frac > 0 ? glow : "#e4e8ef") : "#5b6678" }}>
                        {meta.code}
                      </span>
                      <span className="text-[9px] leading-tight text-ink-300">{meta.label}</span>
                      <span className="mt-0.5 font-mono text-[9px] text-ink-400">
                        {s.done}/{s.total}
                        {s.running ? ` · ${s.running} run` : ""}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
