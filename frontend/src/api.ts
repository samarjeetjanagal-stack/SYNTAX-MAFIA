// Typed API client. Types mirror backend/app/schemas/*.py (field names identical).

// ------------------------------------------------------------------ common
export type Priority = "mandatory" | "preferred";
export type Severity = "critical" | "warning" | "info";
export type ExtractionMethod = "rules" | "llm" | "hybrid";

export interface Evidence {
  source: "resume" | "job";
  doc_id: string;
  section?: string | null;
  line_start: number;
  line_end: number;
  text: string;
}

// ------------------------------------------------------------------ job
export type RequirementKind = "skill" | "experience" | "education" | "certification";
export type DegreeLevel =
  | "doctorate"
  | "masters"
  | "bachelors"
  | "associate"
  | "diploma"
  | "high_school"
  | "certificate";

export interface Requirement {
  requirement_id: string;
  kind: RequirementKind;
  label: string;
  priority: Priority;
  skill_id?: string | null;
  alternatives: string[];
  min_years?: number | null;
  degree_level?: DegreeLevel | null;
  fields_of_study: string[];
  source: "extracted" | "user";
  evidence: Evidence[];
}

export interface JobProfile {
  job_id: string;
  version: number;
  title: string;
  raw_text: string;
  requirements: Requirement[];
  responsibilities: string[];
  domain_keywords: string[];
  seniority?: "intern" | "junior" | "mid" | "senior" | "lead" | "principal" | null;
  method: ExtractionMethod;
  warnings: string[];
}

// ------------------------------------------------------------------ resume
export interface DocumentLine {
  index: number;
  text: string;
  page: number;
}
export interface SourceDocument {
  document_id: string;
  file_name: string;
  media_type: string;
  sha256: string;
  size_bytes: number;
  pages: number;
  lines: DocumentLine[];
  parse_warnings: string[];
}
export interface Section {
  name: string;
  heading?: string | null;
  line_start: number;
  line_end: number;
}
export interface FieldValue {
  value: string;
  confidence: number;
  evidence: Evidence[];
}
export interface ContactInfo {
  name?: FieldValue | null;
  email?: FieldValue | null;
  phone?: FieldValue | null;
  location?: FieldValue | null;
  links: FieldValue[];
}
export interface EducationEntry {
  degree?: string | null;
  degree_level?: string | null;
  field_of_study?: string | null;
  institution?: string | null;
  start?: string | null;
  end?: string | null;
  grade?: string | null;
  confidence: number;
  evidence: Evidence[];
}
export interface ExperienceEntry {
  title?: string | null;
  company?: string | null;
  location?: string | null;
  start?: string | null;
  end?: string | null;
  is_current: boolean;
  duration_months?: number | null;
  description: string[];
  skills_mentioned: string[];
  confidence: number;
  flags: string[];
  evidence: Evidence[];
}
export interface ProjectEntry {
  name: string;
  description: string[];
  skills_mentioned: string[];
  confidence: number;
  evidence: Evidence[];
}
export interface CertificationEntry {
  name: string;
  issuer?: string | null;
  date?: string | null;
  credential_id?: string | null;
  is_complete: boolean;
  confidence: number;
  evidence: Evidence[];
}
export interface SkillMention {
  skill_id: string;
  name: string;
  raw: string[];
  category?: string | null;
  contexts: string[];
  in_taxonomy: boolean;
  evidence: Evidence[];
}
export interface ExtractionReport {
  method: ExtractionMethod;
  llm_provider?: string | null;
  llm_model?: string | null;
  field_confidence: Record<string, number>;
  warnings: string[];
  unassigned_line_ratio: number;
  text_chars: number;
  llm_rejected_items: string[];
}
export interface CandidateProfile {
  candidate_id: string;
  document_id: string;
  file_name: string;
  contact: ContactInfo;
  summary?: string | null;
  sections: Section[];
  education: EducationEntry[];
  experience: ExperienceEntry[];
  projects: ProjectEntry[];
  certifications: CertificationEntry[];
  skills: SkillMention[];
  total_experience_months?: number | null;
  extraction: ExtractionReport;
}

// ------------------------------------------------------------------ evaluation
export type MatchType = "exact" | "synonym" | "related" | "transferable" | "missing";
export type EvidenceStrength = "demonstrated" | "claimed" | "none";

export interface SkillMatch {
  requirement_id: string;
  requirement_label: string;
  priority: Priority;
  match_type: MatchType;
  matched_skill_id?: string | null;
  matched_skill_name?: string | null;
  evidence_strength: EvidenceStrength;
  similarity: number;
  score: number;
  rationale: string;
  evidence: Evidence[];
}
export interface SkillMatchResult {
  candidate_id: string;
  job_version: number;
  matches: SkillMatch[];
  mandatory_coverage: number;
  preferred_coverage: number;
  extra_skills: string[];
}
export interface RoleAssessment {
  index: number;
  title?: string | null;
  company?: string | null;
  duration_months?: number | null;
  relevance: number;
  relevant: boolean;
  matched_terms: string[];
  rationale: string;
  evidence: Evidence[];
}
export interface RequirementCheck {
  requirement_id: string;
  label: string;
  priority: Priority;
  status: "met" | "partially_met" | "not_met" | "unknown";
  detail: string;
  score: number;
  evidence: Evidence[];
}
export interface ExperienceAssessment {
  candidate_id: string;
  job_version: number;
  total_months?: number | null;
  relevant_months?: number | null;
  roles: RoleAssessment[];
  requirement_checks: RequirementCheck[];
  experience_score: number;
  education_score: number;
  projects_certs_score: number;
  relevant_projects: string[];
  inconsistencies: string[];
  explanations: Record<string, string>;
}
export type GapStatus = "absent" | "not_extracted" | "ambiguous";
export interface Gap {
  gap_id: string;
  category: string;
  status: GapStatus;
  severity: Severity;
  requirement_id?: string | null;
  message: string;
  needs_human_review: boolean;
  evidence: Evidence[];
}
export interface GapReport {
  candidate_id: string;
  job_version: number;
  gaps: Gap[];
}

export const CRITERIA = [
  "required_skills",
  "experience",
  "preferred_skills",
  "education",
  "projects_certs",
] as const;
export type Criterion = (typeof CRITERIA)[number];
export const CRITERION_LABEL: Record<Criterion, string> = {
  required_skills: "Required skills",
  experience: "Experience",
  preferred_skills: "Preferred skills",
  education: "Education",
  projects_certs: "Projects & certs",
};
export const CRITERION_COLOR: Record<Criterion, string> = {
  required_skills: "#c6f24e",
  experience: "#7dd3fc",
  preferred_skills: "#a3e635",
  education: "#fbbf24",
  projects_certs: "#e4e8ef",
};

export type MandatoryPolicy = "penalize" | "gate" | "none";
export interface ScoringConfig {
  version: number;
  weights: Record<string, number>;
  mandatory_policy: MandatoryPolicy;
  mandatory_penalty: number;
  claimed_skill_credit: number;
  related_skill_credit: number;
  transferable_skill_credit: number;
}
export interface CriterionScore {
  criterion: Criterion;
  raw: number;
  weight: number;
  contribution: number;
  explanation: string;
  evidence: Evidence[];
}
export interface CandidateEvaluation {
  candidate_id: string;
  candidate_name: string;
  job_version: number;
  config_version: number;
  criteria: CriterionScore[];
  weighted_sum: number;
  mandatory_total: number;
  mandatory_met: number;
  mandatory_missing: string[];
  penalty_factor: number;
  final_score: number;
  rank?: number | null;
  tie_break?: string | null;
  confidence: number;
  needs_human_review: boolean;
  review_reasons: string[];
  strengths: string[];
  weaknesses: string[];
}
export interface RankingEntry {
  rank: number;
  candidate_id: string;
  candidate_name: string;
  final_score: number;
  previous_rank?: number | null;
}
export interface Ranking {
  ranking_id: string;
  job_id: string;
  job_version: number;
  config_version: number;
  entries: RankingEntry[];
  evaluations: CandidateEvaluation[];
  tie_break_policy: string;
}
export interface ReportClaim {
  text: string;
  kind: "strength" | "weakness" | "gap" | "score" | "fact";
  evidence: Evidence[];
}
export interface CandidateReport {
  candidate_id: string;
  candidate_name: string;
  job_id: string;
  job_version: number;
  config_version: number;
  rank: number;
  total_candidates: number;
  final_score: number;
  headline: string;
  claims: ReportClaim[];
  markdown: string;
  disclaimer: string;
}
export interface QACheck {
  name: string;
  passed: boolean;
  severity: Severity;
  detail: string;
  candidate_id?: string | null;
}
export interface QAReport {
  stage: "extraction" | "final";
  candidate_id?: string | null;
  checks: QACheck[];
  passed: boolean;
  correction_requested: boolean;
  human_review: string[];
}

// ------------------------------------------------------------------ agents / runs
export type TaskStatus = "pending" | "running" | "succeeded" | "failed" | "skipped" | "cached";
export type RunStatus = "queued" | "running" | "succeeded" | "partial" | "failed";
export type RunKind = "full" | "rescore" | "requirements_changed";

export const AGENT_NAMES = [
  "resume_intelligence",
  "job_intelligence",
  "skill_matching",
  "experience_qualification",
  "gap_detection",
  "candidate_ranking",
  "evaluation_report",
  "quality_assurance",
] as const;

export interface AgentMessage {
  message_id: string;
  run_id: string;
  task_id: string;
  sender: string;
  recipient: string;
  kind: "task" | "result" | "error" | "qa_feedback" | "correction";
  payload_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}
export interface TaskRecord {
  task_id: string;
  agent: string;
  candidate_id?: string | null;
  depends_on: string[];
  status: TaskStatus;
  attempts: number;
  started_at?: string | null;
  finished_at?: string | null;
  duration_ms?: number | null;
  error?: string | null;
  output_type?: string | null;
  summary?: string | null;
}
export interface RunEvent {
  seq: number;
  run_id: string;
  ts: string;
  type:
    | "run_started"
    | "task_started"
    | "task_succeeded"
    | "task_failed"
    | "task_retry"
    | "task_cached"
    | "task_skipped"
    | "qa_correction"
    | "message"
    | "run_finished";
  task_id?: string | null;
  agent?: string | null;
  candidate_id?: string | null;
  detail?: string | null;
  data: Record<string, unknown>;
}
export interface RunSummary {
  run_id: string;
  job_id: string;
  kind: RunKind;
  status: RunStatus;
  job_version: number;
  config_version: number;
  created_at: string;
  finished_at?: string | null;
  duration_ms?: number | null;
  candidate_ids: string[];
  tasks: TaskRecord[];
  ranking_id?: string | null;
  llm: Record<string, unknown>;
  stats: Record<string, unknown>;
}

// ------------------------------------------------------------------ API objects
export interface CandidateSummary {
  candidate_id: string;
  document_id: string;
  file_name: string;
  size_bytes: number;
  uploaded_at: string;
  name: string | null;
  status: "uploaded" | "extracted" | "failed";
}
export interface JobSummary {
  job_id: string;
  title: string;
  created_at: string;
  job_version: number;
  config_version: number;
  candidate_count: number;
  latest_run: RunSummary | null;
}
export interface JobDetail extends JobSummary {
  description: string;
  profile: JobProfile | null;
  pending_requirements: Requirement[] | null;
  config: ScoringConfig;
  candidates: CandidateSummary[];
  ranking: Ranking | null;
  stale: boolean;
}
export interface CandidateDetail {
  summary: CandidateSummary;
  document: SourceDocument | null;
  profile: CandidateProfile | null;
  skills: SkillMatchResult | null;
  experience: ExperienceAssessment | null;
  gaps: GapReport | null;
  extraction_qa: QAReport | null;
  evaluation: CandidateEvaluation | null;
  report: CandidateReport | null;
  ranking_id: string | null;
}
export interface UploadResult {
  accepted: CandidateSummary[];
  rejected: { file_name: string; reason: string }[];
}
export interface RankingVersion {
  ranking_id: string;
  run_id: string;
  job_version: number;
  config_version: number;
  created_at: string;
  entries: RankingEntry[];
}
export interface CompareRow {
  candidate_id: string;
  name: string;
  rank_a: number | null;
  rank_b: number | null;
  score_a: number | null;
  score_b: number | null;
  rank_delta: number | null;
  score_delta: number | null;
}
export interface RankingCompare {
  a: unknown;
  b: unknown;
  rows: CompareRow[];
  config_diff: unknown;
  job_diff: unknown;
}
export interface AgentInfo {
  name: string;
  title: string;
  description: string;
  output: string;
  uses_llm: boolean;
}
export interface Health {
  status: string;
  version: string;
  llm: { provider: string; model: string; available: boolean; stats?: unknown };
  reference_date: string;
}
export type BenchmarkLatest = { available: false } | (Record<string, unknown> & { available?: true });

// ------------------------------------------------------------------ transport
export const API_BASE = "/api";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

function token(): string | null {
  try {
    return localStorage.getItem("ascend_api_token");
  } catch {
    return null;
  }
}

function authHeaders(method: string): Record<string, string> {
  const t = token();
  return t && method !== "GET" ? { Authorization: `Bearer ${t}` } : {};
}

function describeDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((d) => (d && typeof d === "object" && "msg" in d ? String((d as { msg: unknown }).msg) : JSON.stringify(d)))
      .join("; ");
  return JSON.stringify(detail);
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_BASE + path, {
      method,
      headers: {
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
        ...authHeaders(method),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, "Backend unreachable. Start the API on http://localhost:8000 and retry.");
  }
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    let isJson = false;
    try {
      const j = await res.json();
      isJson = true;
      if (j && "detail" in j) msg = describeDetail(j.detail);
    } catch {
      /* non-JSON error body */
    }
    // The dev/preview proxy answers 500/502/503/504 with a non-JSON body when the API is down.
    if ((res.status >= 502 && res.status <= 504) || (res.status === 500 && !isJson))
      msg = "Backend unreachable (proxy error). Is the API running on port 8000?";
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return (await res.json()) as T;
  return (await res.text()) as unknown as T;
}

const enc = encodeURIComponent;

export const api = {
  health: () => request<Health>("GET", "/health"),
  agents: () => request<AgentInfo[]>("GET", "/agents"),

  listJobs: () => request<JobSummary[]>("GET", "/jobs"),
  createJob: (title: string, description: string) => request<JobDetail>("POST", "/jobs", { title, description }),
  getJob: (id: string) => request<JobDetail>("GET", `/jobs/${enc(id)}`),
  updateDescription: (id: string, description: string, title?: string) =>
    request<JobDetail>("PUT", `/jobs/${enc(id)}/description`, { title, description }),
  updateRequirements: (id: string, requirements: Requirement[]) =>
    request<JobDetail>("PUT", `/jobs/${enc(id)}/requirements`, { requirements }),
  updateConfig: (id: string, config: Omit<ScoringConfig, "version">) =>
    request<JobDetail>("PUT", `/jobs/${enc(id)}/config`, config),
  deleteJob: (id: string) => request<{ deleted: boolean }>("DELETE", `/jobs/${enc(id)}`),

  deleteCandidate: (jobId: string, cid: string) =>
    request<{ deleted: boolean }>("DELETE", `/jobs/${enc(jobId)}/candidates/${enc(cid)}`),
  getCandidate: (jobId: string, cid: string) =>
    request<CandidateDetail>("GET", `/jobs/${enc(jobId)}/candidates/${enc(cid)}`),
  reportUrl: (jobId: string, cid: string, fmt: "md" | "pdf" | "json") =>
    `${API_BASE}/jobs/${enc(jobId)}/candidates/${enc(cid)}/report.${fmt}`,
  getReportJson: (jobId: string, cid: string) =>
    request<CandidateReport>("GET", `/jobs/${enc(jobId)}/candidates/${enc(cid)}/report.json`),

  startRun: (jobId: string, kind: "auto" | RunKind = "auto") =>
    request<RunSummary>("POST", `/jobs/${enc(jobId)}/runs`, { kind }),
  getRun: (runId: string) => request<RunSummary>("GET", `/runs/${enc(runId)}`),
  getEvents: (runId: string, after = -1) => request<RunEvent[]>("GET", `/runs/${enc(runId)}/events?after=${after}`),
  streamUrl: (runId: string) => `${API_BASE}/runs/${enc(runId)}/stream`,
  getMessages: (runId: string) => request<AgentMessage[]>("GET", `/runs/${enc(runId)}/messages`),
  getTaskOutput: (runId: string, taskId: string) =>
    request<unknown>("GET", `/runs/${enc(runId)}/tasks/${enc(taskId)}/output`),

  listRankings: (jobId: string) => request<RankingVersion[]>("GET", `/jobs/${enc(jobId)}/rankings`),
  getRanking: (jobId: string, rid: string) => request<Ranking>("GET", `/jobs/${enc(jobId)}/rankings/${enc(rid)}`),
  compareRankings: (jobId: string, a: string, b: string) =>
    request<RankingCompare>("GET", `/jobs/${enc(jobId)}/rankings/compare?a=${enc(a)}&b=${enc(b)}`),

  benchmarkLatest: () => request<BenchmarkLatest>("GET", "/benchmarks/latest"),
  benchmarkHistory: () => request<{ run_at: string; dataset: unknown; summary: unknown }[]>("GET", "/benchmarks/history"),
  loadDemo: () => request<JobDetail>("POST", "/demo/load"),

  /** Multipart upload with per-batch progress via XMLHttpRequest. */
  uploadResumes(jobId: string, files: File[], onProgress: (fraction: number) => void): Promise<UploadResult> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${API_BASE}/jobs/${enc(jobId)}/resumes`);
      const t = token();
      if (t) xhr.setRequestHeader("Authorization", `Bearer ${t}`);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) onProgress(e.loaded / e.total);
      };
      xhr.onload = () => {
        let body: unknown = null;
        try {
          body = JSON.parse(xhr.responseText);
        } catch {
          /* ignore */
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(body as UploadResult);
        else {
          const detail =
            body && typeof body === "object" && "detail" in body
              ? describeDetail((body as { detail: unknown }).detail)
              : `${xhr.status} ${xhr.statusText}`;
          reject(new ApiError(xhr.status, detail));
        }
      };
      xhr.onerror = () => reject(new ApiError(0, "Backend unreachable during upload."));
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f, f.name));
      xhr.send(fd);
    });
  },
};

export const fmtPct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`;
export const fmtMs = (ms?: number | null) =>
  ms == null ? "-" : ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(ms < 10000 ? 2 : 1)} s`;
export const fmtDate = (s?: string | null) => {
  if (!s) return "-";
  const d = new Date(s);
  return isNaN(d.getTime()) ? s : d.toLocaleString();
};
export const fmtBytes = (n: number) =>
  n < 1024 ? `${n} B` : n < 1024 * 1024 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
export const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));
