import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errMsg, fmtDate } from "../api";
import { useJob } from "../store";
import { ParallaxHero } from "../components/three";
import { Bar, Empty, ErrorBox, Kpi, Loading, Panel, RunStatusChip } from "../components/ui";

export default function Dashboard() {
  const { jobs, jobsError, jobsLoading, refreshJobs, job, jobLoading, jobError, selectJob, setJob } = useJob();
  const nav = useNavigate();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");

  const loadDemo = async () => {
    setBusy(true);
    setErr(null);
    try {
      const j = await api.loadDemo();
      setJob(j);
      selectJob(j.job_id);
      await refreshJobs();
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const create = async () => {
    if (!title.trim() || !desc.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const j = await api.createJob(title.trim(), desc.trim());
      setJob(j);
      selectJob(j.job_id);
      setTitle("");
      setDesc("");
      nav("/job");
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const ranking = job?.ranking;
  const top = ranking?.entries[0];
  const processed = job?.candidates.filter((c) => c.status === "extracted").length ?? 0;
  const failed = job?.candidates.filter((c) => c.status === "failed").length ?? 0;
  const review = ranking?.evaluations.filter((e) => e.needs_human_review).length ?? 0;

  return (
    <div className="space-y-8">
      <ParallaxHero
        title={
          <>
            Every score, <span className="text-lime">traced to a line.</span>
          </>
        }
        subtitle="Eight specialised agents parse resumes, analyse the job, match skills, assess experience, detect gaps, rank, report and audit, with each conclusion linked to the exact source text."
      >
        <button className="btn-primary" onClick={loadDemo} disabled={busy}>
          {busy ? "Working..." : "Load demo dataset"}
        </button>
        <Link className="btn" to="/execution">
          Agent execution center
        </Link>
      </ParallaxHero>

      {err && <ErrorBox error={err} />}
      {jobsError && <ErrorBox error={jobsError} onRetry={refreshJobs} />}

      <div className="grid gap-6 xl:grid-cols-[1fr_380px]">
        <div className="space-y-6">
          {jobsLoading && !jobs.length ? (
            <Loading label="Loading jobs" />
          ) : !job && !jobLoading ? (
            <Empty title="No job yet">Create a job on the right or load the demo dataset to see the pipeline end to end.</Empty>
          ) : jobError ? (
            <ErrorBox error={jobError} />
          ) : job ? (
            <>
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <h2 className="font-display text-2xl font-semibold">{job.title}</h2>
                <div className="font-mono text-xs text-ink-400">
                  job v{job.job_version} · config v{job.config_version} · created {fmtDate(job.created_at)}
                </div>
              </div>
              {job.stale && (
                <div className="rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
                  The job, scoring config or resumes changed since the latest ranking. <Link to="/execution" className="underline">Re-run the evaluation</Link> to refresh it.
                </div>
              )}
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <Kpi label="Candidates" value={job.candidate_count} hint={`${job.candidates.length} uploaded`} />
                <Kpi label="Processed" value={processed} hint={failed ? `${failed} failed extraction` : "extracted profiles"} />
                <Kpi
                  label="Latest run"
                  value={job.latest_run ? <RunStatusChip status={job.latest_run.status} /> : <span className="text-base text-ink-400">none</span>}
                  hint={job.latest_run ? `${job.latest_run.kind} · ${fmtDate(job.latest_run.created_at)}` : "run the agents to rank"}
                />
                <Kpi label="Top candidate" value={top ? top.final_score.toFixed(1) : "-"} hint={top ? top.candidate_name : "no ranking yet"} />
              </div>

              <Panel
                title="Ranking summary"
                action={
                  <Link to="/rankings" className="btn-ghost">
                    Full ranking
                  </Link>
                }
              >
                {!ranking ? (
                  <Empty title="Not ranked yet">
                    Upload resumes and <Link className="text-lime underline" to="/execution">run the evaluation</Link>.
                  </Empty>
                ) : (
                  <div className="space-y-2.5">
                    {ranking.entries.slice(0, 8).map((e) => (
                      <Link key={e.candidate_id} to={`/candidates/${e.candidate_id}`} className="grid grid-cols-[2.5rem_1fr_4rem] items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-ink-800">
                        <span className="font-mono text-sm text-ink-400">#{e.rank}</span>
                        <div>
                          <div className="text-sm text-ink-100">{e.candidate_name}</div>
                          <div className="mt-1">
                            <Bar value={e.final_score / 100} />
                          </div>
                        </div>
                        <span className="text-right font-mono text-sm tabular-nums">{e.final_score.toFixed(1)}</span>
                      </Link>
                    ))}
                    <div className="pt-2 text-xs text-ink-400">
                      {ranking.entries.length} ranked · {review} flagged for human review · tie-break: {ranking.tie_break_policy}
                    </div>
                  </div>
                )}
              </Panel>
            </>
          ) : (
            <Loading />
          )}
        </div>

        <div className="space-y-6">
          <Panel title="Jobs">
            {!jobs.length ? (
              <div className="text-sm text-ink-400">No jobs.</div>
            ) : (
              <ul className="space-y-1">
                {jobs.map((j) => (
                  <li key={j.job_id}>
                    <button
                      onClick={() => selectJob(j.job_id)}
                      className={`w-full rounded-lg px-3 py-2 text-left transition ${j.job_id === job?.job_id ? "bg-ink-800 ring-1 ring-lime/40" : "hover:bg-ink-800"}`}
                    >
                      <div className="truncate text-sm text-ink-100">{j.title}</div>
                      <div className="mt-0.5 font-mono text-[10px] text-ink-400">
                        {j.candidate_count} candidates · v{j.job_version}/{j.config_version}
                        {j.latest_run && ` · ${j.latest_run.status}`}
                      </div>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="New job">
            <div className="space-y-3">
              <input className="input" placeholder="Job title" value={title} onChange={(e) => setTitle(e.target.value)} />
              <textarea className="input min-h-[140px] font-mono text-xs" placeholder="Paste the job description" value={desc} onChange={(e) => setDesc(e.target.value)} />
              <button className="btn-primary w-full justify-center" disabled={busy || !title.trim() || !desc.trim()} onClick={create}>
                Create job
              </button>
            </div>
          </Panel>
        </div>
      </div>
    </div>
  );
}
