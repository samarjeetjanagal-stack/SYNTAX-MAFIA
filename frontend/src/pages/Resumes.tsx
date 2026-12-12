import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { motion, AnimatePresence } from "framer-motion";
import { api, errMsg, fmtBytes, fmtDate } from "../api";
import { useJob } from "../store";
import { Bar, Chip, Empty, ErrorBox, NeedJob, PageHeader, Panel } from "../components/ui";

interface Item {
  key: string;
  file: File;
  progress: number;
  state: "queued" | "uploading" | "accepted" | "rejected" | "error";
  reason?: string;
}

const ACCEPT = ".pdf,.docx,.txt,.md";

export default function Resumes() {
  const { job, refreshJob, jobError } = useJob();
  const [items, setItems] = useState<Item[]>([]);
  const [drag, setDrag] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  if (jobError) return <ErrorBox error={jobError} />;
  if (!job) return <NeedJob />;

  const patch = (key: string, p: Partial<Item>) => setItems((xs) => xs.map((x) => (x.key === key ? { ...x, ...p } : x)));

  const uploadOne = async (it: Item) => {
    patch(it.key, { state: "uploading" });
    try {
      const res = await api.uploadResumes(job.job_id, [it.file], (f) => patch(it.key, { progress: f }));
      if (res.accepted.length) patch(it.key, { state: "accepted", progress: 1 });
      else patch(it.key, { state: "rejected", progress: 1, reason: res.rejected[0]?.reason ?? "rejected" });
    } catch (e) {
      patch(it.key, { state: "error", reason: errMsg(e) });
    }
  };

  const enqueue = async (files: FileList | File[]) => {
    const arr = Array.from(files);
    if (!arr.length) return;
    setErr(null);
    const newItems: Item[] = arr.map((f, i) => ({ key: `${Date.now()}-${i}-${f.name}`, file: f, progress: 0, state: "queued" }));
    setItems((xs) => [...newItems, ...xs]);
    // upload with a small concurrency so each file reports its own progress
    const queue = newItems.slice();
    const worker = async () => {
      for (let it = queue.shift(); it; it = queue.shift()) await uploadOne(it);
    };
    await Promise.all([worker(), worker(), worker()]);
    await refreshJob();
  };

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    void enqueue(e.dataTransfer.files);
  };

  const remove = async (cid: string) => {
    try {
      await api.deleteCandidate(job.job_id, cid);
      await refreshJob();
    } catch (e) {
      setErr(errMsg(e));
    }
  };

  return (
    <div>
      <PageHeader eyebrow="Resumes" title="Candidate intake">
        <Link className="btn-primary" to="/execution">
          Run evaluation
        </Link>
      </PageHeader>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
        onClick={() => inputRef.current?.click()}
        role="button"
        tabIndex={0}
        onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
        className={`relative flex cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-14 text-center transition ${drag ? "border-lime bg-lime/5" : "border-ink-600 hover:border-ink-400"}`}
        style={{ perspective: 800 }}
      >
        <motion.div animate={{ rotateX: drag ? 18 : 0, y: drag ? -6 : 0 }} className="mb-4 flex gap-1" style={{ transformStyle: "preserve-3d" }}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-14 w-11 rounded border border-ink-500 bg-ink-800" style={{ transform: `translateZ(${i * 10}px) rotate(${(i - 1) * 8}deg)` }} />
          ))}
        </motion.div>
        <div className="font-display text-lg font-semibold">Drop resumes here or click to browse</div>
        <div className="mt-1 text-xs text-ink-400">PDF, DOCX, TXT, MD · up to 10 MB each · content-sniffed on the server</div>
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPT}
          className="hidden"
          onChange={(e) => {
            if (e.target.files) void enqueue(e.target.files);
            e.target.value = "";
          }}
        />
      </div>

      {err && <div className="mt-4"><ErrorBox error={err} /></div>}

      {items.length > 0 && (
        <Panel title="Upload results" className="mt-6" action={<button className="btn-ghost" onClick={() => setItems([])}>clear</button>}>
          <ul className="space-y-2">
            <AnimatePresence initial={false}>
              {items.map((it) => (
                <motion.li key={it.key} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="grid grid-cols-[1fr_auto] items-center gap-3 rounded-lg bg-ink-850 px-3 py-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm">{it.file.name}</span>
                      <span className="font-mono text-[10px] text-ink-400">{fmtBytes(it.file.size)}</span>
                    </div>
                    <div className="mt-1.5">
                      <Bar value={it.progress} color={it.state === "rejected" || it.state === "error" ? "#f87171" : it.state === "accepted" ? "#4ade80" : "#c6f24e"} height={4} />
                    </div>
                    {it.reason && <div className="mt-1 text-xs text-bad">{it.reason}</div>}
                  </div>
                  <Chip tone={it.state === "accepted" ? "ok" : it.state === "rejected" || it.state === "error" ? "bad" : "neutral"}>
                    {it.state === "uploading" ? `${Math.round(it.progress * 100)}%` : it.state}
                  </Chip>
                </motion.li>
              ))}
            </AnimatePresence>
          </ul>
        </Panel>
      )}

      <Panel title={`Candidates (${job.candidates.length})`} className="mt-6">
        {!job.candidates.length ? (
          <Empty title="No resumes uploaded">Add 10-20 resumes for this job, or load the demo dataset from the dashboard.</Empty>
        ) : (
          <div className="overflow-x-auto">
            <table className="table-base">
              <thead>
                <tr>
                  <th>Candidate</th>
                  <th>File</th>
                  <th>Size</th>
                  <th>Uploaded</th>
                  <th>Status</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {job.candidates.map((c) => (
                  <tr key={c.candidate_id}>
                    <td>
                      <Link className="text-ink-100 hover:text-lime" to={`/candidates/${c.candidate_id}`}>
                        {c.name ?? <span className="text-ink-400">not extracted yet</span>}
                      </Link>
                    </td>
                    <td className="font-mono text-xs text-ink-300">{c.file_name}</td>
                    <td className="font-mono text-xs">{fmtBytes(c.size_bytes)}</td>
                    <td className="text-xs text-ink-300">{fmtDate(c.uploaded_at)}</td>
                    <td>
                      <Chip tone={c.status === "extracted" ? "ok" : c.status === "failed" ? "bad" : "neutral"}>{c.status}</Chip>
                    </td>
                    <td className="text-right">
                      <button
                        className="btn-ghost hover:text-bad"
                        onClick={() => {
                          if (confirm(`Remove ${c.name ?? c.file_name} from this job?`)) void remove(c.candidate_id);
                        }}
                      >
                        delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}
