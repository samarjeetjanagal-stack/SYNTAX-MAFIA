import { useMemo, useState } from "react";
import { api, CRITERIA, CRITERION_COLOR, CRITERION_LABEL, errMsg, type MandatoryPolicy, type Requirement, type RequirementKind, type ScoringConfig } from "../api";
import { useJob } from "../store";
import { Chip, Empty, ErrorBox, EvidenceHover, NeedJob, PageHeader, Panel } from "../components/ui";

const slug = (s: string) =>
  s
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9+#.]+/g, "_")
    .replace(/^_+|_+$/g, "");

export default function JobWorkspace() {
  const { job, setJob, jobError } = useJob();
  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;
  return (
    <div>
      <PageHeader eyebrow="Job workspace" title={job.title}>
        <span className="font-mono text-xs text-ink-400">
          job v{job.job_version} · config v{job.config_version}
        </span>
      </PageHeader>
      <div className="grid gap-6 xl:grid-cols-2">
        <DescriptionEditor key={`d${job.job_id}${job.job_version}`} />
        <ConfigEditor key={`c${job.job_id}${job.config_version}`} />
      </div>
      <div className="mt-6">
        <RequirementsEditor key={`r${job.job_id}${job.job_version}`} onSaved={setJob} />
      </div>
    </div>
  );
}

function DescriptionEditor() {
  const { job, setJob } = useJob();
  const [title, setTitle] = useState(job!.title);
  const [desc, setDesc] = useState(job!.description);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const dirty = title !== job!.title || desc !== job!.description;
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      setJob(await api.updateDescription(job!.job_id, desc, title));
      setSaved(true);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Panel
      title="Description"
      action={
        <button className="btn-primary" onClick={save} disabled={!dirty || busy}>
          {busy ? "Saving..." : "Save new version"}
        </button>
      }
    >
      {err && <div className="mb-3"><ErrorBox error={err} /></div>}
      {saved && !dirty && <div className="mb-3 text-xs text-ok">Saved. Requirements are re-extracted on the next run.</div>}
      <input className="input mb-3" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Job title" />
      <textarea className="input min-h-[300px] font-mono text-xs leading-relaxed" value={desc} onChange={(e) => setDesc(e.target.value)} aria-label="Job description" />
    </Panel>
  );
}

function ConfigEditor() {
  const { job, setJob } = useJob();
  const base = job!.config;
  const [cfg, setCfg] = useState<ScoringConfig>(() => ({ ...base, weights: { ...base.weights } }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const total = CRITERIA.reduce((s, c) => s + (cfg.weights[c] ?? 0), 0);
  const dirty = JSON.stringify(cfg) !== JSON.stringify(base);

  const setW = (c: string, v: number) => setCfg((x) => ({ ...x, weights: { ...x.weights, [c]: v } }));
  const setF = (k: keyof ScoringConfig, v: number) => setCfg((x) => ({ ...x, [k]: v }));

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      const { version: _v, ...rest } = cfg;
      void _v;
      setJob(await api.updateConfig(job!.job_id, rest));
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title="Scoring configuration"
      action={
        <button className="btn-primary" onClick={save} disabled={!dirty || busy || total <= 0}>
          {busy ? "Saving..." : "Save config"}
        </button>
      }
    >
      {err && <div className="mb-3"><ErrorBox error={err} /></div>}
      <div className="mb-2 flex h-2 overflow-hidden rounded-full bg-ink-700" aria-hidden>
        {total > 0 && CRITERIA.map((c) => <div key={c} style={{ width: `${((cfg.weights[c] ?? 0) / total) * 100}%`, background: CRITERION_COLOR[c] }} />)}
      </div>
      <div className="space-y-4">
        {CRITERIA.map((c) => {
          const w = cfg.weights[c] ?? 0;
          return (
            <div key={c}>
              <div className="flex items-center justify-between text-sm">
                <label htmlFor={`w-${c}`} className="flex items-center gap-2">
                  <span className="h-2 w-2 rounded-full" style={{ background: CRITERION_COLOR[c] }} />
                  {CRITERION_LABEL[c]}
                </label>
                <span className="font-mono text-xs text-ink-300">
                  raw {w.toFixed(2)} · <span className="text-ink-100">{total > 0 ? ((w / total) * 100).toFixed(1) : "0.0"}%</span>
                </span>
              </div>
              <input id={`w-${c}`} type="range" min={0} max={1} step={0.01} value={w} onChange={(e) => setW(c, Number(e.target.value))} className="mt-1 w-full accent-[#c6f24e]" />
            </div>
          );
        })}
        {total <= 0 && <div className="text-xs text-bad">At least one weight must be positive.</div>}
      </div>
      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <div>
          <label className="label" htmlFor="policy">
            Mandatory policy
          </label>
          <select id="policy" className="input mt-1" value={cfg.mandatory_policy} onChange={(e) => setCfg((x) => ({ ...x, mandatory_policy: e.target.value as MandatoryPolicy }))}>
            <option value="penalize">penalize - multiply by missing share</option>
            <option value="gate">gate - complete candidates rank first</option>
            <option value="none">none - weights only</option>
          </select>
        </div>
        {(
          [
            ["mandatory_penalty", "Mandatory penalty"],
            ["claimed_skill_credit", "Claimed-only skill credit"],
            ["related_skill_credit", "Related skill credit"],
            ["transferable_skill_credit", "Transferable skill credit"],
          ] as const
        ).map(([k, label]) => (
          <div key={k}>
            <div className="flex justify-between">
              <label className="label" htmlFor={k}>
                {label}
              </label>
              <span className="font-mono text-xs">{cfg[k].toFixed(2)}</span>
            </div>
            <input id={k} type="range" min={0} max={1} step={0.05} value={cfg[k]} onChange={(e) => setF(k, Number(e.target.value))} className="mt-2 w-full accent-[#c6f24e]" disabled={k === "mandatory_penalty" && cfg.mandatory_policy !== "penalize"} />
          </div>
        ))}
      </div>
    </Panel>
  );
}

function RequirementsEditor({ onSaved }: { onSaved: (j: import("../api").JobDetail) => void }) {
  const { job } = useJob();
  const initial = job!.pending_requirements ?? job!.profile?.requirements ?? [];
  const [reqs, setReqs] = useState<Requirement[]>(initial);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [kind, setKind] = useState<RequirementKind>("skill");
  const [label, setLabel] = useState("");
  const [years, setYears] = useState("");
  const [priority, setPriority] = useState<"mandatory" | "preferred">("mandatory");
  const dirty = JSON.stringify(reqs) !== JSON.stringify(initial);


  const groups = useMemo(() => ({ mandatory: reqs.filter((r) => r.priority === "mandatory"), preferred: reqs.filter((r) => r.priority === "preferred") }), [reqs]);

  const add = () => {
    const l = label.trim();
    if (!l) return;
    const s = slug(l);
    const id = kind === "skill" ? `skill:${s}` : `user:${kind}:${s}`;
    if (reqs.some((r) => r.requirement_id === id)) {
      setErr(`Requirement ${id} already exists`);
      return;
    }
    const r: Requirement = {
      requirement_id: id,
      kind,
      label: l,
      priority,
      skill_id: kind === "skill" ? s : null,
      alternatives: [],
      min_years: kind === "experience" && years ? Number(years) : null,
      degree_level: null,
      fields_of_study: [],
      source: "user",
      evidence: [],
    };
    setReqs((x) => [...x, r]);
    setLabel("");
    setYears("");
    setErr(null);
  };

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      onSaved(await api.updateRequirements(job!.job_id, reqs));
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel
      title={
        <span>
          Requirements {job!.pending_requirements && <Chip tone="warn">pending - not yet evaluated</Chip>}
        </span>
      }
      action={
        <div className="flex gap-2">
          <button className="btn" disabled={!dirty} onClick={() => setReqs(initial)}>
            Reset
          </button>
          <button className="btn-primary" disabled={!dirty || busy} onClick={save}>
            {busy ? "Saving..." : "Save requirements"}
          </button>
        </div>
      }
    >
      {err && <div className="mb-3"><ErrorBox error={err} /></div>}
      {!reqs.length ? (
        <Empty title="No requirements yet">Requirements are extracted by the Job Intelligence agent on the first run. You can also add them manually below.</Empty>
      ) : (
        <div className="grid gap-6 md:grid-cols-2">
          {(["mandatory", "preferred"] as const).map((p) => (
            <div key={p}>
              <div className="label mb-2">
                {p} ({groups[p].length})
              </div>
              <ul className="space-y-1.5">
                {groups[p].map((r) => (
                  <li key={r.requirement_id} className="flex items-center gap-2 rounded-lg border border-ink-700 bg-ink-850 px-3 py-2">
                    <EvidenceHover evidence={r.evidence}>
                      <span className="text-sm text-ink-100 underline decoration-ink-500 decoration-dotted underline-offset-4">{r.label}</span>
                    </EvidenceHover>
                    <Chip>{r.kind}</Chip>
                    {r.min_years != null && <Chip tone="info">{r.min_years}+ yrs</Chip>}
                    {r.source === "user" && <Chip tone="lime">user</Chip>}
                    {!r.evidence.length && r.source === "extracted" && <Chip tone="warn">no evidence</Chip>}
                    <div className="ml-auto flex gap-1">
                      <button className="btn-ghost" onClick={() => setReqs((x) => x.map((y) => (y.requirement_id === r.requirement_id ? { ...y, priority: y.priority === "mandatory" ? "preferred" : "mandatory" } : y)))} title="Toggle priority">
                        {p === "mandatory" ? "make preferred" : "make mandatory"}
                      </button>
                      <button className="btn-ghost hover:text-bad" onClick={() => setReqs((x) => x.filter((y) => y.requirement_id !== r.requirement_id))} aria-label={`Remove ${r.label}`}>
                        remove
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
      <div className="mt-6 grid gap-2 border-t border-ink-700 pt-4 md:grid-cols-[140px_1fr_110px_140px_auto]">
        <select className="input" value={kind} onChange={(e) => setKind(e.target.value as RequirementKind)} aria-label="Requirement kind">
          <option value="skill">skill</option>
          <option value="experience">experience</option>
          <option value="education">education</option>
          <option value="certification">certification</option>
        </select>
        <input className="input" placeholder={kind === "skill" ? "Skill, e.g. Python" : "Label"} value={label} onChange={(e) => setLabel(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} />
        <input className="input" placeholder="min years" type="number" min={0} value={years} onChange={(e) => setYears(e.target.value)} disabled={kind !== "experience"} />
        <select className="input" value={priority} onChange={(e) => setPriority(e.target.value as "mandatory" | "preferred")} aria-label="Priority">
          <option value="mandatory">mandatory</option>
          <option value="preferred">preferred</option>
        </select>
        <button className="btn" onClick={add} disabled={!label.trim()}>
          Add
        </button>
      </div>
      {job!.profile?.warnings.length ? (
        <div className="mt-4 text-xs text-warn">
          {job!.profile.warnings.map((w, i) => (
            <div key={i}>! {w}</div>
          ))}
        </div>
      ) : null}
    </Panel>
  );
}
