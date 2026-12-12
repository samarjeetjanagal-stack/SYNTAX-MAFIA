"""Contracts for matching, assessment, gaps, scoring, ranking, reports and QA
(outputs of Agents C-H)."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import Field, model_validator

from .common import Evidence, Priority, Severity, StrictModel

# --------------------------------------------------------------------------- C
MatchType = Literal["exact", "synonym", "related", "transferable", "missing"]
EvidenceStrength = Literal["demonstrated", "claimed", "none"]


class SkillMatch(StrictModel):
    requirement_id: str
    requirement_label: str
    priority: Priority
    match_type: MatchType
    matched_skill_id: Optional[str] = None
    matched_skill_name: Optional[str] = None
    evidence_strength: EvidenceStrength
    similarity: float = Field(ge=0, le=1, description="Semantic/lexical similarity of the matched term (1.0 for exact)")
    score: float = Field(ge=0, le=1, description="Credit awarded for this requirement")
    rationale: str
    evidence: List[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _missing_has_no_credit(self) -> "SkillMatch":
        if self.match_type == "missing" and self.score != 0:
            raise ValueError("a missing skill cannot receive credit")
        if self.match_type != "missing" and not self.evidence:
            raise ValueError("a matched skill must cite evidence")
        return self


class SkillMatchResult(StrictModel):
    candidate_id: str
    job_version: int
    matches: List[SkillMatch]
    mandatory_coverage: float = Field(ge=0, le=1)
    preferred_coverage: float = Field(ge=0, le=1)
    extra_skills: List[str] = Field(default_factory=list, description="Candidate skills not asked for by the job")


# --------------------------------------------------------------------------- D
class RoleAssessment(StrictModel):
    index: int = Field(description="Index into CandidateProfile.experience")
    title: Optional[str] = None
    company: Optional[str] = None
    duration_months: Optional[int] = None
    relevance: float = Field(ge=0, le=1)
    relevant: bool
    matched_terms: List[str] = Field(default_factory=list)
    rationale: str
    evidence: List[Evidence] = Field(default_factory=list)


class RequirementCheck(StrictModel):
    requirement_id: str
    label: str
    priority: Priority
    status: Literal["met", "partially_met", "not_met", "unknown"]
    detail: str
    score: float = Field(ge=0, le=1)
    evidence: List[Evidence] = Field(default_factory=list)


class ExperienceAssessment(StrictModel):
    candidate_id: str
    job_version: int
    total_months: Optional[int] = None
    relevant_months: Optional[int] = None
    roles: List[RoleAssessment] = Field(default_factory=list)
    requirement_checks: List[RequirementCheck] = Field(
        default_factory=list, description="experience / education / certification requirements"
    )
    experience_score: float = Field(ge=0, le=1)
    education_score: float = Field(ge=0, le=1)
    projects_certs_score: float = Field(ge=0, le=1)
    relevant_projects: List[str] = Field(default_factory=list)
    inconsistencies: List[str] = Field(default_factory=list)
    explanations: Dict[str, str] = Field(default_factory=dict)


# --------------------------------------------------------------------------- E
GapCategory = Literal[
    "missing_mandatory",
    "missing_preferred",
    "incomplete_employment",
    "unspecified_duration",
    "missing_certification_details",
    "ambiguous_skill",
    "unverifiable_claim",
    "missing_evidence",
    "extraction_failure",
    "missing_contact",
    "employment_gap",
    "inconsistency",
]
GapStatus = Literal[
    "absent",  # genuinely not in the resume (text search confirms)
    "not_extracted",  # present in the text but the extractor did not capture it
    "ambiguous",  # present but unclear / insufficiently supported
]


class Gap(StrictModel):
    gap_id: str
    category: GapCategory
    status: GapStatus
    severity: Severity
    requirement_id: Optional[str] = None
    message: str
    needs_human_review: bool = False
    evidence: List[Evidence] = Field(default_factory=list)


class GapReport(StrictModel):
    candidate_id: str
    job_version: int
    gaps: List[Gap]

    def by_category(self, category: str) -> List[Gap]:
        return [g for g in self.gaps if g.category == category]


# --------------------------------------------------------------------------- F
CRITERIA = ("required_skills", "experience", "preferred_skills", "education", "projects_certs")
Criterion = Literal["required_skills", "experience", "preferred_skills", "education", "projects_certs"]

DEFAULT_WEIGHTS: Dict[str, float] = {
    "required_skills": 0.35,
    "experience": 0.25,
    "preferred_skills": 0.15,
    "education": 0.15,
    "projects_certs": 0.10,
}


class ScoringConfig(StrictModel):
    version: int = Field(default=1, ge=1)
    weights: Dict[str, float] = Field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    mandatory_policy: Literal["penalize", "gate", "none"] = Field(
        default="penalize",
        description=(
            "penalize: final score multiplied by (1 - penalty * share of mandatory skills missing); "
            "gate: candidates missing any mandatory skill rank below all who have them; none: weights only"
        ),
    )
    mandatory_penalty: float = Field(default=0.5, ge=0, le=1)
    claimed_skill_credit: float = Field(
        default=0.6, ge=0, le=1, description="Share of credit for a skill listed but never demonstrated in roles/projects"
    )
    related_skill_credit: float = Field(default=0.5, ge=0, le=1)
    transferable_skill_credit: float = Field(default=0.25, ge=0, le=1)

    @model_validator(mode="after")
    def _valid_weights(self) -> "ScoringConfig":
        unknown = set(self.weights) - set(CRITERIA)
        if unknown:
            raise ValueError(f"unknown criteria: {sorted(unknown)}")
        for k in CRITERIA:
            self.weights.setdefault(k, 0.0)
        if any(v < 0 or v > 1 for v in self.weights.values()):
            raise ValueError("each weight must be between 0 and 1")
        if sum(self.weights.values()) <= 0:
            raise ValueError("at least one weight must be positive")
        return self

    def normalized_weights(self) -> Dict[str, float]:
        total = sum(self.weights.values())
        return {k: self.weights[k] / total for k in CRITERIA}


class CriterionScore(StrictModel):
    criterion: Criterion
    raw: float = Field(ge=0, le=1, description="Score for this criterion before weighting")
    weight: float = Field(ge=0, le=1, description="Normalized weight")
    contribution: float = Field(ge=0, le=1, description="raw * weight")
    explanation: str
    evidence: List[Evidence] = Field(default_factory=list)


class CandidateEvaluation(StrictModel):
    candidate_id: str
    candidate_name: str
    job_version: int
    config_version: int
    criteria: List[CriterionScore]
    weighted_sum: float = Field(ge=0, le=1)
    mandatory_total: int
    mandatory_met: int
    mandatory_missing: List[str] = Field(default_factory=list)
    penalty_factor: float = Field(ge=0, le=1)
    final_score: float = Field(ge=0, le=100)
    rank: Optional[int] = None
    tie_break: Optional[str] = None
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool = False
    review_reasons: List[str] = Field(default_factory=list)
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)


class RankingEntry(StrictModel):
    rank: int = Field(ge=1)
    candidate_id: str
    candidate_name: str
    final_score: float
    previous_rank: Optional[int] = None


class Ranking(StrictModel):
    ranking_id: str
    job_id: str
    job_version: int
    config_version: int
    entries: List[RankingEntry]
    evaluations: List[CandidateEvaluation]
    tie_break_policy: str


# --------------------------------------------------------------------------- G
class ReportClaim(StrictModel):
    text: str
    kind: Literal["strength", "weakness", "gap", "score", "fact"]
    evidence: List[Evidence] = Field(default_factory=list)


class CandidateReport(StrictModel):
    candidate_id: str
    candidate_name: str
    job_id: str
    job_version: int
    config_version: int
    rank: int
    total_candidates: int
    final_score: float
    headline: str
    claims: List[ReportClaim]
    markdown: str
    disclaimer: str


# --------------------------------------------------------------------------- H
class QACheck(StrictModel):
    name: str
    passed: bool
    severity: Severity
    detail: str
    candidate_id: Optional[str] = None


class QAReport(StrictModel):
    stage: Literal["extraction", "final"]
    candidate_id: Optional[str] = None
    checks: List[QACheck]
    passed: bool = Field(description="False when any critical check failed")
    correction_requested: bool = False
    human_review: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------- bundles
from .resume import ResumeAnalysis  # noqa: E402


class CandidateBundle(StrictModel):
    """Everything known about one candidate for one job version; input to F and G."""

    resume: ResumeAnalysis
    skills: SkillMatchResult
    experience: ExperienceAssessment
    gaps: GapReport
    extraction_qa: Optional[QAReport] = None

    @property
    def candidate_id(self) -> str:
        return self.resume.profile.candidate_id
