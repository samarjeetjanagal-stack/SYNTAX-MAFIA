"""Agent A - Resume Intelligence: parse an upload and extract a CandidateProfile."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Tuple

from ..engine.extract import extract_profile
from ..engine.llm_extract import llm_assist
from ..engine.parsing import parse_document
from ..schemas.resume import CandidateProfile, ResumeAnalysis, SourceDocument, StoredUpload
from ..security.injection import detect_injection
from .base import Agent, AgentContext


def _parse_and_extract(upload: StoredUpload) -> Tuple[SourceDocument, CandidateProfile]:
    data = Path(upload.path).read_bytes()
    doc = parse_document(data, upload.file_name, upload.document_id)
    return doc, extract_profile(doc, upload.candidate_id)


def _weak(profile: CandidateProfile) -> bool:
    fc = profile.extraction.field_confidence
    mean = sum(fc.values()) / len(fc) if fc else 0.0
    real_sections = [s for s in profile.sections if s.name != "header"]
    return profile.contact.name is None or len(real_sections) < 2 or mean < 0.6


class ResumeIntelligenceAgent(Agent):
    name = "resume_intelligence"
    title = "Resume Intelligence"
    description = ("Parses PDF/DOCX/TXT resumes into numbered lines and extracts contact, experience, education, "
                   "projects, certifications and skills with line-level evidence; optional verified LLM assist.")
    output_type = ResumeAnalysis
    uses_llm = True

    async def run(self, ctx: AgentContext, **inputs) -> ResumeAnalysis:
        upload: StoredUpload = inputs["upload"]
        if isinstance(upload, dict):
            upload = StoredUpload.model_validate(upload)
        doc, profile = await asyncio.to_thread(_parse_and_extract, upload)

        mode = os.environ.get("LLM_ASSIST", "auto").lower()
        llm = ctx.llm
        if llm is not None and getattr(llm, "available", False) and mode != "never":
            if ctx.hints.get("strategy") == "llm_assist" or mode == "always" or _weak(profile):
                profile, _ = await llm_assist(doc, profile, llm)

        injections = detect_injection([l.text for l in doc.lines])
        warnings = list(doc.parse_warnings) + list(profile.extraction.warnings)
        if warnings or injections:
            await ctx.post("message", "ExtractionWarnings", {
                "candidate_id": upload.candidate_id,
                "document_id": upload.document_id,
                "file_name": upload.file_name,
                "warnings": warnings,
                "injection": injections[:10],
                "method": profile.extraction.method.value,
            })
        return ResumeAnalysis(document=doc, profile=profile)

    def summarize(self, output: ResumeAnalysis) -> str:  # type: ignore[override]
        p = output.profile
        return (f"{p.display_name} · {len(p.skills)} skills · {len(p.experience)} roles · "
                f"{len(p.education)} edu · {p.extraction.method.value}")
