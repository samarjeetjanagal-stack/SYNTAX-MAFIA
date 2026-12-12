import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, errMsg, type JobDetail, type JobSummary } from "./api";

interface JobState {
  jobs: JobSummary[];
  jobsError: string | null;
  jobsLoading: boolean;
  jobId: string | null;
  job: JobDetail | null;
  jobError: string | null;
  jobLoading: boolean;
  selectJob: (id: string | null) => void;
  refreshJobs: () => Promise<void>;
  refreshJob: () => Promise<void>;
  setJob: (j: JobDetail) => void;
  activeRunId: string | null;
  setActiveRunId: (id: string | null) => void;
}

const Ctx = createContext<JobState | null>(null);
const KEY = "ascend_job_id";

export function JobProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobsError, setJobsError] = useState<string | null>(null);
  const [jobsLoading, setJobsLoading] = useState(true);
  const [jobId, setJobId] = useState<string | null>(() => localStorage.getItem(KEY));
  const [job, setJobState] = useState<JobDetail | null>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const [jobLoading, setJobLoading] = useState(false);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);

  const refreshJobs = useCallback(async () => {
    setJobsLoading(true);
    try {
      const list = await api.listJobs();
      setJobs(list);
      setJobsError(null);
      setJobId((cur) => {
        if (cur && list.some((j) => j.job_id === cur)) return cur;
        return list[0]?.job_id ?? null;
      });
    } catch (e) {
      setJobsError(errMsg(e));
    } finally {
      setJobsLoading(false);
    }
  }, []);

  const refreshJob = useCallback(async () => {
    if (!jobId) {
      setJobState(null);
      return;
    }
    setJobLoading(true);
    try {
      const j = await api.getJob(jobId);
      setJobState(j);
      setJobError(null);
    } catch (e) {
      setJobError(errMsg(e));
    } finally {
      setJobLoading(false);
    }
  }, [jobId]);

  useEffect(() => {
    void refreshJobs();
  }, [refreshJobs]);

  useEffect(() => {
    if (jobId) localStorage.setItem(KEY, jobId);
    else localStorage.removeItem(KEY);
    setActiveRunId(null);
    void refreshJob();
  }, [jobId, refreshJob]);

  const setJob = useCallback((j: JobDetail) => {
    setJobState(j);
    setJobs((list) => {
      const summary: JobSummary = {
        job_id: j.job_id,
        title: j.title,
        created_at: j.created_at,
        job_version: j.job_version,
        config_version: j.config_version,
        candidate_count: j.candidate_count,
        latest_run: j.latest_run,
      };
      const i = list.findIndex((x) => x.job_id === j.job_id);
      if (i < 0) return [summary, ...list];
      const copy = list.slice();
      copy[i] = summary;
      return copy;
    });
  }, []);

  return (
    <Ctx.Provider
      value={{
        jobs,
        jobsError,
        jobsLoading,
        jobId,
        job,
        jobError,
        jobLoading,
        selectJob: setJobId,
        refreshJobs,
        refreshJob,
        setJob,
        activeRunId,
        setActiveRunId,
      }}
    >
      {children}
    </Ctx.Provider>
  );
}

export function useJob(): JobState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useJob outside JobProvider");
  return v;
}
