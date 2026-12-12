"""Skill taxonomy: canonicalization, mention finding and skill relations.

Relations between two canonical skills, strongest first:
  exact        same skill, same surface form as the canonical name
  synonym      same skill, reached through an alias ("k8s" -> Kubernetes)
  related      linked in the taxonomy ("Django" ~ "Python"), symmetric
  transferable same category where the category is transferable ("AWS" ~ "Azure")
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .text import normalize

DATA = Path(__file__).parent / "data" / "skills_taxonomy.json"
_BOUND_L = r"(?<![a-z0-9+#])"
_BOUND_R = r"(?![a-z0-9+#]|\.[a-z0-9])"


@dataclass
class SkillEntry:
    id: str
    name: str
    category: str
    aliases: List[str]
    related: Set[str] = field(default_factory=set)
    case_sensitive: List[str] = field(default_factory=list)
    ambiguous: bool = False
    # context regexes: a mention whose surrounding text matches one is not this skill ("Head Chef" is not Chef Infra)
    exclude: List["re.Pattern[str]"] = field(default_factory=list)


@dataclass(frozen=True)
class Mention:
    skill_id: str
    surface: str  # text as it appears
    start: int
    end: int
    via_alias: bool
    case_sensitive_hit: bool


class Taxonomy:
    def __init__(self, data: dict):
        self.version: str = data.get("version", "0")
        self.transferable: Set[str] = set(data.get("transferable_categories", []))
        self.skills: Dict[str, SkillEntry] = {}
        for s in data["skills"]:
            self.skills[s["id"]] = SkillEntry(
                id=s["id"],
                name=s["name"],
                category=s["cat"],
                aliases=list(s.get("aliases", [])),
                related=set(s.get("related", [])),
                case_sensitive=list(s.get("cs", [])),
                ambiguous=bool(s.get("ambiguous", False)),
                exclude=[re.compile(x, re.IGNORECASE) for x in s.get("exclude", [])],
            )
        # make `related` symmetric
        for sid, e in list(self.skills.items()):
            for r in list(e.related):
                if r in self.skills:
                    self.skills[r].related.add(sid)
        # surface form -> (skill_id, is_alias)
        self._surface: Dict[str, Tuple[str, bool]] = {}
        cs_lower = {normalize(f) for e in self.skills.values() for f in e.case_sensitive}
        for e in self.skills.values():
            if normalize(e.name) not in cs_lower:
                self._surface[normalize(e.name)] = (e.id, False)
            if normalize(e.id.replace("_", " ")) not in cs_lower:
                self._surface.setdefault(normalize(e.id.replace("_", " ")), (e.id, True))
            for a in e.aliases:
                if normalize(a) not in cs_lower:
                    self._surface.setdefault(normalize(a), (e.id, True))
        forms = sorted(self._surface, key=len, reverse=True)
        self._ci_re = re.compile(_BOUND_L + "(" + "|".join(re.escape(f) for f in forms if len(f) > 1) + ")" + _BOUND_R)
        cs_forms = sorted({f: e.id for e in self.skills.values() for f in e.case_sensitive}.items(), key=lambda kv: -len(kv[0]))
        self._cs_map = dict(cs_forms)
        self._cs_re = (
            re.compile(r"(?<![A-Za-z0-9+#])(" + "|".join(re.escape(f) for f, _ in cs_forms) + r")(?![A-Za-z0-9+#]|-[A-Za-z])")
            if cs_forms
            else None
        )

    # ------------------------------------------------------------------ lookup
    def get(self, skill_id: str) -> Optional[SkillEntry]:
        return self.skills.get(skill_id)

    def name(self, skill_id: str) -> str:
        e = self.skills.get(skill_id)
        if e:
            return e.name
        return skill_id[4:] if skill_id.startswith("raw:") else skill_id

    def canonicalize(self, term: str) -> Optional[str]:
        """Map a free-text skill term to a canonical id (exact surface or alias)."""
        n = normalize(term).strip(" .,;:-")
        if n in self._surface:
            return self._surface[n][0]
        for e in self.skills.values():  # case-sensitive short forms ("Go", "R", "C")
            if term.strip() in e.case_sensitive:
                return e.id
        return None

    def is_alias(self, term: str) -> bool:
        n = normalize(term)
        return n in self._surface and self._surface[n][1]

    # ------------------------------------------------------------------ search
    def find_mentions(self, text: str, *, allow_case_sensitive: bool = True) -> List[Mention]:
        """All skill mentions in `text`, longest-match first, non-overlapping."""
        norm = normalize(text)
        found: List[Mention] = []
        taken: List[Tuple[int, int]] = []

        def free(a: int, b: int) -> bool:
            return all(b <= s or a >= e for s, e in taken)

        # normalize() may shift offsets slightly (accents/whitespace); offsets refer to `norm`.
        for m in self._ci_re.finditer(norm):
            sid, is_alias = self._surface[m.group(1)]
            if free(*m.span()):
                taken.append(m.span())
                found.append(Mention(sid, m.group(1), m.start(), m.end(), is_alias, False))
        if allow_case_sensitive and self._cs_re is not None:
            for m in self._cs_re.finditer(text):
                sid = self._cs_map[m.group(1)]
                found.append(Mention(sid, m.group(1), m.start(), m.end(), True, True))
        return [m for m in found if not self._excluded(m, norm if not m.case_sensitive_hit else text)]

    def _excluded(self, m: "Mention", src: str) -> bool:
        e = self.skills.get(m.skill_id)
        if not e or not e.exclude:
            return False
        window = src[max(0, m.start - 40): m.end + 40]
        return any(rx.search(window) for rx in e.exclude)

    # ---------------------------------------------------------------- relation
    def relation(self, required: str, candidate: str) -> Optional[str]:
        """How candidate skill `candidate` relates to required skill `required`."""
        if required == candidate:
            return "exact"
        a, b = self.skills.get(required), self.skills.get(candidate)
        if not a or not b:
            return None
        if candidate in a.related:
            return "related"
        if a.category == b.category and a.category in self.transferable:
            return "transferable"
        return None

    def similarity(self, a: str, b: str) -> float:
        """Lexical-semantic similarity of two skill ids/terms in [0,1].

        Character trigram Jaccard over names + aliases. Used as a secondary signal
        (never alone) and reported transparently as `similarity`.
        """
        def grams(sid: str) -> Set[str]:
            e = self.skills.get(sid)
            words = [e.name] + e.aliases if e else [sid.replace("raw:", "")]
            g: Set[str] = set()
            for w in words:
                w = f"  {normalize(w)} "
                g |= {w[i : i + 3] for i in range(len(w) - 2)}
            return g

        ga, gb = grams(a), grams(b)
        return len(ga & gb) / len(ga | gb) if ga and gb else 0.0

    def all_ids(self) -> Iterable[str]:
        return self.skills.keys()


@lru_cache(maxsize=1)
def get_taxonomy() -> Taxonomy:
    return Taxonomy(json.loads(DATA.read_text(encoding="utf-8")))
