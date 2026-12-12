"""Contracts for documents and extracted candidate profiles (Agent A output)."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import Field

from .common import Evidence, ExtractionMethod, StrictModel

SkillContext = Literal[
    "skills_section",  # listed in a skills block only (a claim)
    "experience",  # mentioned inside a job description (demonstrated)
    "project",  # mentioned inside a project (demonstrated)
    "summary",
    "certification",
    "education",
    "other",
]


class DocumentLine(StrictModel):
    index: int
    text: str
    page: int = 1


class SourceDocument(StrictModel):
    """A parsed upload. `lines` is the single coordinate system for evidence."""

    document_id: str
    file_name: str
    media_type: str
    sha256: str
    size_bytes: int
    pages: int = 1
    lines: List[DocumentLine]
    parse_warnings: List[str] = Field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)


class Section(StrictModel):
    name: Literal[
        "header",
        "summary",
        "experience",
        "education",
        "skills",
        "projects",
        "certifications",
        "awards",
        "publications",
        "languages",
        "interests",
        "references",
        "other",
    ]
    heading: Optional[str] = None
    line_start: int
    line_end: int


class FieldValue(StrictModel):
    value: str
    confidence: float = Field(ge=0, le=1)
    evidence: List[Evidence] = Field(default_factory=list)


class ContactInfo(StrictModel):
    name: Optional[FieldValue] = None
    email: Optional[FieldValue] = None
    phone: Optional[FieldValue] = None
    location: Optional[FieldValue] = None
    links: List[FieldValue] = Field(default_factory=list)


class EducationEntry(StrictModel):
    degree: Optional[str] = None
    degree_level: Optional[
        Literal["doctorate", "masters", "bachelors", "associate", "diploma", "high_school", "certificate", "unknown"]
    ] = None
    field_of_study: Optional[str] = None
    institution: Optional[str] = None
    start: Optional[str] = Field(default=None, description="YYYY or YYYY-MM")
    end: Optional[str] = Field(default=None, description="YYYY or YYYY-MM, or 'present'")
    grade: Optional[str] = None
    confidence: float = Field(ge=0, le=1)
    evidence: List[Evidence] = Field(default_factory=list)


class ExperienceEntry(StrictModel):
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    start: Optional[str] = Field(default=None, description="YYYY-MM or YYYY")
    end: Optional[str] = Field(default=None, description="YYYY-MM, YYYY, or None")
    is_current: bool = False
    duration_months: Optional[int] = Field(default=None, ge=0, description="None when dates are missing")
    description: List[str] = Field(default_factory=list, description="Bullet/description lines")
    skills_mentioned: List[str] = Field(default_factory=list, description="Canonical skill ids found in this role")
    confidence: float = Field(ge=0, le=1)
    flags: List[str] = Field(default_factory=list, description="e.g. missing_dates, missing_company")
    evidence: List[Evidence] = Field(default_factory=list)


class ProjectEntry(StrictModel):
    name: str
    description: List[str] = Field(default_factory=list)
    skills_mentioned: List[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    evidence: List[Evidence] = Field(default_factory=list)


class CertificationEntry(StrictModel):
    name: str
    issuer: Optional[str] = None
    date: Optional[str] = None
    credential_id: Optional[str] = None
    is_complete: bool = Field(description="False when issuer and date are both missing")
    confidence: float = Field(ge=0, le=1)
    evidence: List[Evidence] = Field(default_factory=list)


class SkillMention(StrictModel):
    skill_id: str = Field(description="Canonical taxonomy id, or 'raw:<normalized text>' when unknown")
    name: str = Field(description="Display name (canonical name when known)")
    raw: List[str] = Field(default_factory=list, description="Surface forms seen in the resume")
    category: Optional[str] = None
    contexts: List[SkillContext] = Field(default_factory=list)
    in_taxonomy: bool = True
    evidence: List[Evidence] = Field(default_factory=list)

    @property
    def demonstrated(self) -> bool:
        return any(c in ("experience", "project") for c in self.contexts)


class ExtractionReport(StrictModel):
    method: ExtractionMethod
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    field_confidence: dict[str, float] = Field(default_factory=dict)
    warnings: List[str] = Field(default_factory=list)
    unassigned_line_ratio: float = Field(ge=0, le=1, description="Share of non-empty lines outside any recognised section")
    text_chars: int = 0
    llm_rejected_items: List[str] = Field(
        default_factory=list, description="LLM suggestions dropped because they had no support in the source text"
    )


class CandidateProfile(StrictModel):
    candidate_id: str
    document_id: str
    file_name: str
    contact: ContactInfo
    summary: Optional[str] = None
    sections: List[Section] = Field(default_factory=list)
    education: List[EducationEntry] = Field(default_factory=list)
    experience: List[ExperienceEntry] = Field(default_factory=list)
    projects: List[ProjectEntry] = Field(default_factory=list)
    certifications: List[CertificationEntry] = Field(default_factory=list)
    skills: List[SkillMention] = Field(default_factory=list)
    total_experience_months: Optional[int] = Field(
        default=None, description="Union of dated roles (overlaps merged); None when no role has dates"
    )
    extraction: ExtractionReport

    @property
    def display_name(self) -> str:
        return self.contact.name.value if self.contact.name else self.file_name


class StoredUpload(StrictModel):
    """An accepted, stored upload waiting for Agent A."""

    document_id: str
    candidate_id: str
    file_name: str
    media_type: str
    sha256: str
    size_bytes: int
    path: str


class ResumeAnalysis(StrictModel):
    """Agent A output: the parsed document (the evidence coordinate system) and the profile."""

    document: SourceDocument
    profile: CandidateProfile
