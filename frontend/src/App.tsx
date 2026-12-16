import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { AmbientBackground, PageTransition, ScrollProgress } from "./components/motion";
import { useJob } from "./store";
import Dashboard from "./pages/Dashboard";
import JobWorkspace from "./pages/JobWorkspace";
import Resumes from "./pages/Resumes";
import Execution from "./pages/Execution";
import Rankings from "./pages/Rankings";
import CandidateDetailPage from "./pages/CandidateDetail";
import Reports from "./pages/Reports";
import DynamicEval from "./pages/DynamicEval";
import Benchmark from "./pages/Benchmark";

const NAV = [
  { to: "/", label: "Dashboard", code: "01" },
  { to: "/job", label: "Job workspace", code: "02" },
  { to: "/resumes", label: "Resumes", code: "03" },
  { to: "/execution", label: "Agent execution", code: "04" },
  { to: "/rankings", label: "Rankings", code: "05" },
  { to: "/reports", label: "Reports", code: "06" },
  { to: "/dynamic", label: "Dynamic evaluation", code: "07" },
  { to: "/benchmark", label: "Benchmark lab", code: "08" },
];

function Logo() {
  return (
    <div className="flex items-center gap-3">
      <motion.svg width="30" height="30" viewBox="0 0 32 32" aria-hidden className="logo-glow" whileHover={{ rotate: -8, scale: 1.08 }}>
        <rect x="1" y="1" width="30" height="30" rx="8" fill="#0b0e13" stroke="#2a3240" />
        <path className="draw-path" pathLength={1} d="M8 23 L16 9 L24 23" fill="none" stroke="#c6f24e" strokeWidth="2.6" strokeLinejoin="round" strokeLinecap="round" />
        <path className="draw-path draw-late" pathLength={1} d="M12 18 H20" stroke="#c6f24e" strokeWidth="2.2" strokeLinecap="round" />
      </motion.svg>
      <div>
        <div className="font-display text-lg font-bold leading-none tracking-[0.18em] text-ink-100">ASCEND</div>
        <div className="mt-1 text-[10px] uppercase tracking-[0.16em] text-ink-400">Candidate intelligence</div>
      </div>
    </div>
  );
}

export default function App() {
  const { jobs, jobId, selectJob, job } = useJob();
  const location = useLocation();
  return (
    <div className="flex min-h-full">
      <ScrollProgress />
      <AmbientBackground />
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-ink-800 bg-ink-950/90 px-4 py-6 lg:flex">
        <Logo />
        <div className="mt-8">
          <label className="label" htmlFor="job-select">
            Active job
          </label>
          <select id="job-select" className="input mt-2 truncate" value={jobId ?? ""} onChange={(e) => selectJob(e.target.value || null)}>
            {!jobs.length && <option value="">No jobs yet</option>}
            {jobs.map((j) => (
              <option key={j.job_id} value={j.job_id}>
                {j.title}
              </option>
            ))}
          </select>
          {job && (
            <div className="mt-2 font-mono text-[10px] text-ink-400">
              job v{job.job_version} · config v{job.config_version}
              {job.stale && <span className="ml-2 text-warn">stale</span>}
            </div>
          )}
        </div>
        <nav className="mt-8 flex flex-col gap-0.5" aria-label="Main">
          {NAV.map((n, i) => (
            <motion.div key={n.to} initial={{ opacity: 0, x: -14 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.15 + i * 0.05, duration: 0.35 }}>
            <NavLink
              to={n.to}
              end={n.to === "/"}
              className={({ isActive }) =>
                `group relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition ${isActive ? "text-ink-100" : "text-ink-300 hover:bg-ink-900 hover:text-ink-100"}`
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && (
                    <motion.span layoutId="nav-active" className="absolute inset-0 -z-10 rounded-lg border border-lime/20 bg-ink-800"
                      transition={{ type: "spring", stiffness: 420, damping: 34 }} />
                  )}
                  <span className={`font-mono text-[10px] transition-colors ${isActive ? "text-lime" : "text-ink-500 group-hover:text-lime/70"}`}>{n.code}</span>
                  <span className="transition-transform duration-200 group-hover:translate-x-0.5">{n.label}</span>
                  {isActive && <motion.span layoutId="nav-dot" className="ml-auto h-1.5 w-1.5 rounded-full bg-lime shadow-[0_0_8px_#c6f24e]" />}
                </>
              )}
            </NavLink>
            </motion.div>
          ))}
        </nav>
        <div className="mt-auto text-[11px] leading-relaxed text-ink-400">Eight agents · evidence-linked scoring · versioned rankings</div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* compact nav for small screens */}
        <div className="flex items-center gap-3 overflow-x-auto border-b border-ink-800 px-4 py-3 lg:hidden">
          <Logo />
          <select className="input w-44" value={jobId ?? ""} onChange={(e) => selectJob(e.target.value || null)} aria-label="Active job">
            {jobs.map((j) => (
              <option key={j.job_id} value={j.job_id}>
                {j.title}
              </option>
            ))}
          </select>
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"} className={({ isActive }) => `whitespace-nowrap text-xs ${isActive ? "text-lime" : "text-ink-300"}`}>
              {n.label}
            </NavLink>
          ))}
        </div>

        <main className="mx-auto w-full max-w-[1400px] flex-1 px-5 py-8 md:px-10">
          <AnimatePresence mode="wait" initial={false}>
          <PageTransition key={location.pathname}>
          <Routes location={location}>
            <Route path="/" element={<Dashboard />} />
            <Route path="/job" element={<JobWorkspace />} />
            <Route path="/resumes" element={<Resumes />} />
            <Route path="/execution" element={<Execution />} />
            <Route path="/rankings" element={<Rankings />} />
            <Route path="/candidates/:cid" element={<CandidateDetailPage />} />
            <Route path="/reports" element={<Reports />} />
            <Route path="/dynamic" element={<DynamicEval />} />
            <Route path="/benchmark" element={<Benchmark />} />
            <Route path="*" element={<div className="text-ink-300">Page not found.</div>} />
          </Routes>
          </PageTransition>
          </AnimatePresence>
        </main>

        <footer className="border-t border-ink-800 px-5 py-4 text-[11px] leading-relaxed text-ink-400 md:px-10">
          ASCEND is decision support, not a decision maker. Scores are computed from evidence found in the submitted documents; missing evidence is not proof of
          missing ability. Every shortlist, rejection and hiring decision requires human review.
        </footer>
      </div>
    </div>
  );
}
