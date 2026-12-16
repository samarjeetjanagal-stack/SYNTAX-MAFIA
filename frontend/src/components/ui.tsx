import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import { CountUp } from "./motion";
import type { Evidence, Severity, TaskStatus } from "../api";

export function PageHeader({ eyebrow, title, children }: { eyebrow?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        {eyebrow && (
          <motion.div className="label mb-2 text-lime" initial={{ opacity: 0, letterSpacing: "0.4em" }} animate={{ opacity: 1, letterSpacing: "0.14em" }} transition={{ duration: 0.6 }}>
            {eyebrow}
          </motion.div>
        )}
        <h1 className="font-display text-3xl font-bold tracking-tight text-ink-100" aria-label={title}>
          {title.split(" ").map((w, i) => (
            <motion.span key={i} className="mr-[0.25em] inline-block" aria-hidden
              initial={{ opacity: 0, y: 14, rotateX: -60 }} animate={{ opacity: 1, y: 0, rotateX: 0 }}
              transition={{ delay: 0.05 + i * 0.06, duration: 0.45, ease: [0.22, 1, 0.36, 1] }}>
              {w}
            </motion.span>
          ))}
        </h1>
        <motion.div className="mt-2 h-[2px] w-16 origin-left rounded bg-gradient-to-r from-lime to-transparent" initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ delay: 0.25, duration: 0.6 }} />
      </div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}

export function Panel({ title, action, children, className = "" }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <motion.section
      className={`panel panel-pad panel-glow ${className}`}
      initial={{ opacity: 0, y: 14 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-30px" }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      onMouseMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        e.currentTarget.style.setProperty("--mx", `${e.clientX - r.left}px`);
        e.currentTarget.style.setProperty("--my", `${e.clientY - r.top}px`);
      }}
    >
      {(title || action) && (
        <div className="mb-4 flex items-center justify-between gap-3">
          {title && <h2 className="font-display text-sm font-semibold uppercase tracking-[0.12em] text-ink-200">{title}</h2>}
          {action}
        </div>
      )}
      {children}
    </motion.section>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-10 text-sm text-ink-300" role="status">
      <span className="flex gap-1" aria-hidden>
        {[0, 1, 2].map((i) => (
          <motion.span key={i} className="h-2 w-2 rounded-full bg-lime" animate={{ y: [0, -6, 0], opacity: [0.4, 1, 0.4] }}
            transition={{ duration: 0.9, repeat: Infinity, delay: i * 0.15, ease: "easeInOut" }} />
        ))}
      </span>
      {label}...
    </div>
  );
}

export function ErrorBox({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="rounded-xl border border-bad/40 bg-bad/10 px-4 py-3 text-sm text-red-200" role="alert">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="font-semibold text-bad">Request failed</div>
          <div className="mt-1 text-red-200/90">{error}</div>
        </div>
        {onRetry && (
          <button className="btn" onClick={onRetry}>
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-ink-600 px-6 py-10 text-center">
      <div className="font-display text-base font-semibold text-ink-200">{title}</div>
      {children && <div className="mt-2 text-sm text-ink-300">{children}</div>}
    </div>
  );
}

export function NeedJob() {
  return (
    <Empty title="No job selected">
      Pick or create a job on the <Link className="text-lime underline" to="/">Dashboard</Link> first.
    </Empty>
  );
}

const SEV: Record<Severity, string> = {
  critical: "border-bad/50 bg-bad/10 text-bad",
  warning: "border-warn/50 bg-warn/10 text-warn",
  info: "border-info/40 bg-info/10 text-info",
};
export function SeverityChip({ s }: { s: Severity }) {
  return <span className={`chip ${SEV[s]}`}>{s}</span>;
}

export function Chip({ children, tone = "neutral", title }: { children: ReactNode; tone?: "neutral" | "lime" | "ok" | "warn" | "bad" | "info"; title?: string }) {
  const cls = {
    neutral: "border-ink-600 bg-ink-800 text-ink-200",
    lime: "border-lime/50 bg-lime/10 text-lime",
    ok: "border-ok/40 bg-ok/10 text-ok",
    warn: "border-warn/50 bg-warn/10 text-warn",
    bad: "border-bad/50 bg-bad/10 text-bad",
    info: "border-info/40 bg-info/10 text-info",
  }[tone];
  return (
    <span className={`chip ${cls}`} title={title}>
      {children}
    </span>
  );
}

export const STATUS_COLOR: Record<TaskStatus, string> = {
  pending: "#5b6678",
  running: "#c6f24e",
  succeeded: "#4ade80",
  cached: "#7dd3fc",
  failed: "#f87171",
  skipped: "#8a94a6",
};

export function StatusDot({ status }: { status: TaskStatus }) {
  return (
    <span
      className={`inline-block h-2 w-2 shrink-0 rounded-full ${status === "running" ? "animate-pulse" : ""}`}
      style={{ background: STATUS_COLOR[status] }}
      aria-label={status}
    />
  );
}

export function RunStatusChip({ status }: { status: string }) {
  const tone = status === "succeeded" ? "ok" : status === "failed" ? "bad" : status === "partial" ? "warn" : status === "running" ? "lime" : "neutral";
  return <Chip tone={tone}>{status}</Chip>;
}

/** Hover/focus tooltip that shows evidence quotes with line numbers. */
export function EvidenceHover({ evidence, children }: { evidence: Evidence[]; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  if (!evidence.length) return <>{children}</>;
  return (
    <span className="relative inline-block" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} tabIndex={0}>
      {children}
      {open && (
        <span className="absolute left-0 top-full z-30 mt-2 block w-80 rounded-lg border border-ink-600 bg-ink-850 p-3 text-xs shadow-2xl">
          <span className="label mb-1 block">Evidence</span>
          {evidence.slice(0, 4).map((e, i) => (
            <EvidenceQuote key={i} e={e} />
          ))}
        </span>
      )}
    </span>
  );
}

export function EvidenceQuote({ e, onClick, active }: { e: Evidence; onClick?: () => void; active?: boolean }) {
  const loc = e.line_start === e.line_end ? `L${e.line_start + 1}` : `L${e.line_start + 1}-${e.line_end + 1}`;
  const body = (
    <>
      <span className="mr-2 font-mono text-[10px] text-lime">{loc}</span>
      <span className="text-ink-200">&ldquo;{e.text}&rdquo;</span>
    </>
  );
  if (onClick)
    return (
      <button onClick={onClick} className={`mt-1 block w-full rounded border-l-2 px-2 py-1 text-left text-xs transition ${active ? "border-lime bg-lime/10" : "border-ink-500 hover:border-lime hover:bg-ink-800"}`}>
        {body}
      </button>
    );
  return <span className="mt-1 block border-l-2 border-ink-500 pl-2">{body}</span>;
}

export function Bar({ value, color = "#c6f24e", height = 6 }: { value: number; color?: string; height?: number }) {
  return (
    <div className="w-full overflow-hidden rounded-full bg-ink-700" style={{ height }}>
      <motion.div
        className="bar-shine relative h-full overflow-hidden rounded-full"
        style={{ background: color }}
        initial={{ width: 0 }}
        whileInView={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }}
        viewport={{ once: true }}
        transition={{ duration: 0.9, ease: [0.16, 1, 0.3, 1] }}
      />
    </div>
  );
}

export function Kpi({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <motion.div
      className="panel panel-pad kpi-card relative overflow-hidden"
      initial={{ opacity: 0, y: 16, scale: 0.97 }}
      whileInView={{ opacity: 1, y: 0, scale: 1 }}
      viewport={{ once: true }}
      whileHover={{ y: -4, transition: { duration: 0.2 } }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
    >
      <div className="label">{label}</div>
      <div className="mt-2 font-display text-3xl font-bold tabular-nums text-ink-100">
        <CountUp value={value} />
      </div>
      {hint && <div className="mt-1 truncate text-xs text-ink-300">{hint}</div>}
    </motion.div>
  );
}

export function JsonView({ value }: { value: unknown }) {
  return <pre className="scrollbar-thin max-h-[480px] overflow-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-relaxed text-ink-200">{JSON.stringify(value, null, 2)}</pre>;
}

/** Very small markdown renderer: headings, lists, bold, italics, code, paragraphs, tables as preformatted text. */
export function Markdown({ text }: { text: string }) {
  const lines = text.split(/\r?\n/);
  const out: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      out.push(
        <ul key={`ul${out.length}`} className="my-2 list-disc space-y-1 pl-5">
          {list.map((l, i) => (
            <li key={i}>{inline(l)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  lines.forEach((raw, i) => {
    const l = raw.trimEnd();
    const m = /^(#{1,4})\s+(.*)$/.exec(l);
    if (m) {
      flush();
      const lvl = m[1].length;
      const cls = lvl === 1 ? "text-xl font-bold mt-4" : lvl === 2 ? "text-lg font-semibold mt-4" : "text-base font-semibold mt-3";
      out.push(
        <div key={i} className={`font-display text-ink-100 ${cls}`}>
          {inline(m[2])}
        </div>,
      );
    } else if (/^\s*[-*]\s+/.test(l)) {
      list.push(l.replace(/^\s*[-*]\s+/, ""));
    } else if (l.startsWith("|")) {
      flush();
      if (/^\|[\s\-:|]+\|$/.test(l)) return;
      out.push(
        <div key={i} className="font-mono text-xs text-ink-200">
          {l.split("|").slice(1, -1).map((c) => c.trim()).join("  ·  ")}
        </div>,
      );
    } else if (l.startsWith(">")) {
      flush();
      out.push(
        <blockquote key={i} className="my-2 border-l-2 border-lime/60 pl-3 text-ink-300">
          {inline(l.replace(/^>\s?/, ""))}
        </blockquote>,
      );
    } else if (!l.trim()) {
      flush();
    } else {
      flush();
      out.push(
        <p key={i} className="my-1.5 text-ink-200">
          {inline(l)}
        </p>,
      );
    }
  });
  flush();
  return <div className="text-sm leading-relaxed">{out}</div>;
}

function inline(s: string): ReactNode[] {
  const parts = s.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g);
  return parts.map((p, i) => {
    if (p.startsWith("**") && p.endsWith("**")) return <strong key={i} className="text-ink-100">{p.slice(2, -2)}</strong>;
    if (p.startsWith("`") && p.endsWith("`")) return <code key={i} className="rounded bg-ink-800 px-1 font-mono text-xs text-lime">{p.slice(1, -1)}</code>;
    if (p.startsWith("*") && p.endsWith("*") && p.length > 2) return <em key={i}>{p.slice(1, -1)}</em>;
    return <span key={i}>{p}</span>;
  });
}
