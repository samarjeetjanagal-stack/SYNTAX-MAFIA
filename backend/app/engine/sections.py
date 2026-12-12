"""Section detection by heading dictionary."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from ..schemas.resume import Section
from .text import normalize

HEADINGS: Dict[str, List[str]] = {
    "experience": [
        "experience", "work experience", "professional experience", "employment history", "employment",
        "work history", "career history", "relevant experience", "internships", "internship", "internship experience",
        "professional background", "experience summary",
    ],
    "education": ["education", "academic", "academics", "academic background", "academic qualifications",
                  "educational qualifications", "education and training", "qualifications", "academic details"],
    "skills": ["skills", "technical skills", "core competencies", "key skills", "competencies", "skills summary",
               "technologies", "tech stack", "tools and technologies", "technical expertise", "skill set", "skillset",
               "areas of expertise", "expertise"],
    "projects": ["projects", "personal projects", "academic projects", "key projects", "selected projects", "project experience"],
    "certifications": ["certifications", "certification", "licenses", "licenses and certifications",
                       "licenses & certifications", "certifications & licenses", "certificates", "courses", "training"],
    "summary": ["summary", "professional summary", "profile", "objective", "career objective", "about", "about me",
                "profile summary", "career summary", "executive summary", "overview"],
    "awards": ["awards", "honors", "honours", "achievements", "awards and honors", "awards & achievements", "accomplishments"],
    "publications": ["publications", "papers", "research"],
    "languages": ["languages", "languages known", "spoken languages"],
    "interests": ["interests", "hobbies", "hobbies and interests", "hobbies & interests", "extracurricular activities"],
    "references": ["references", "referees"],
}
_LOOKUP = {normalize(v): k for k, vs in HEADINGS.items() for v in vs}


def heading_name(line: str) -> Optional[str]:
    """Section name when `line` is a heading, else None."""
    t = line.strip()
    if not t or len(t) > 45:
        return None
    t = re.sub(r"^[#=\-*\s]+|[#=\-*\s]+$", "", t)
    t = t.rstrip(":").strip()
    n = normalize(t).replace("&", "and")
    n = re.sub(r"\s+", " ", n)
    if n in _LOOKUP:
        return _LOOKUP[n]
    n2 = normalize(t)
    return _LOOKUP.get(n2)


def detect_sections(lines: List) -> List[Section]:
    texts = [(l.text if hasattr(l, "text") else str(l)) for l in lines]
    if not texts:
        return []
    out: List[Section] = []
    cur_name, cur_heading, cur_start = "header", None, 0
    for i, t in enumerate(texts):
        name = heading_name(t)
        if name is None:
            continue
        if i > cur_start or cur_name != "header":
            if i - 1 >= cur_start:
                out.append(Section(name=cur_name, heading=cur_heading, line_start=cur_start, line_end=i - 1))
            elif cur_name != "header":  # empty section (heading only)
                out.append(Section(name=cur_name, heading=cur_heading, line_start=cur_start - 1, line_end=cur_start - 1))
        cur_name, cur_heading, cur_start = name, t, i + 1
    if cur_start <= len(texts) - 1:
        out.append(Section(name=cur_name, heading=cur_heading, line_start=cur_start, line_end=len(texts) - 1))
    elif cur_name != "header":
        out.append(Section(name=cur_name, heading=cur_heading, line_start=cur_start - 1, line_end=cur_start - 1))
    return out
