"""Pure metric functions for the ASCEND benchmark. No app imports, stdlib only."""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Dict, Hashable, Iterable, List, Optional, Sequence, Tuple

# ------------------------------------------------------------------ sets / P-R-F


def _div(a: float, b: float) -> float:
    return a / b if b else 0.0


def set_prf(pred: Iterable, gold: Iterable) -> dict:
    """Precision / recall / F1 of a predicted set against a gold set.

    Empty pred and empty gold is a perfect score (nothing to find, nothing claimed).
    """
    p, g = set(pred), set(gold)
    tp, fp, fn = len(p & g), len(p - g), len(g - p)
    if not p and not g:
        return {"precision": 1.0, "recall": 1.0, "f1": 1.0, "tp": 0, "fp": 0, "fn": 0}
    prec, rec = _div(tp, tp + fp), _div(tp, tp + fn)
    f1 = _div(2 * prec * rec, prec + rec)
    return {"precision": prec, "recall": rec, "f1": f1, "tp": tp, "fp": fp, "fn": fn}


def micro_prf(pairs: Iterable[Tuple[Iterable, Iterable]]) -> dict:
    """Micro-averaged P/R/F1 over many (pred, gold) set pairs."""
    tp = fp = fn = 0
    for pred, gold in pairs:
        r = set_prf(pred, gold)
        tp, fp, fn = tp + r["tp"], fp + r["fp"], fn + r["fn"]
    prec, rec = _div(tp, tp + fp), _div(tp, tp + fn)
    if tp + fp + fn == 0:
        prec = rec = 1.0
    return {"precision": prec, "recall": rec, "f1": _div(2 * prec * rec, prec + rec), "tp": tp, "fp": fp, "fn": fn}


def binary_prf(pred: Sequence[bool], gold: Sequence[bool]) -> dict:
    """Binary classification metrics (positive class = True)."""
    if len(pred) != len(gold):
        raise ValueError("pred and gold must have the same length")
    tp = sum(1 for p, g in zip(pred, gold) if p and g)
    fp = sum(1 for p, g in zip(pred, gold) if p and not g)
    fn = sum(1 for p, g in zip(pred, gold) if not p and g)
    tn = sum(1 for p, g in zip(pred, gold) if not p and not g)
    prec, rec = _div(tp, tp + fp), _div(tp, tp + fn)
    return {
        "precision": prec, "recall": rec, "f1": _div(2 * prec * rec, prec + rec),
        "accuracy": _div(tp + tn, len(pred)), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "n": len(pred),
    }


# --------------------------------------------------------------- field accuracy


def norm_str(s: Optional[str]) -> str:
    if s is None:
        return ""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9@+]+", " ", s.lower())
    return " ".join(s.split())


def str_equal(pred: Optional[str], gold: Optional[str]) -> bool:
    """Normalised string equality (case, punctuation, accents, whitespace ignored)."""
    return norm_str(pred) == norm_str(gold)


def phone_equal(pred: Optional[str], gold: Optional[str]) -> bool:
    d = lambda x: re.sub(r"\D", "", x or "")  # noqa: E731
    return d(pred) == d(gold)


_PRESENT = {"present", "current", "now", "ongoing", ""}


def norm_date(d) -> Optional[str]:
    """'YYYY-MM' / 'YYYY' / None. 'present' and empty -> None."""
    if d is None:
        return None
    s = str(d).strip().lower()
    if s in _PRESENT:
        return None
    m = re.match(r"^(\d{4})(?:[-/.](\d{1,2}))?", s)
    if not m:
        return s
    return f"{m.group(1)}-{int(m.group(2)):02d}" if m.group(2) else m.group(1)


def date_equal(pred, gold) -> bool:
    """Dates equal at the gold precision: year-only gold compares years, YYYY-MM compares months."""
    p, g = norm_date(pred), norm_date(gold)
    if g is None or p is None:
        return p is None and g is None
    if len(g) == 4:
        return p[:4] == g
    return p == g


def accuracy(flags: Iterable[bool]) -> Optional[float]:
    f = list(flags)
    return sum(1 for x in f if x) / len(f) if f else None


def token_jaccard(a: Optional[str], b: Optional[str]) -> float:
    x, y = set(norm_str(a).split()), set(norm_str(b).split())
    if not x and not y:
        return 1.0
    return len(x & y) / len(x | y) if x | y else 0.0


def align(pred: List[dict], gold: List[dict], key=lambda p, g: 0.0, threshold: float = 0.0) -> List[Tuple[Optional[int], int]]:
    """Greedy best alignment of gold items to predicted items by similarity `key(p, g)`.

    Returns (pred_index or None, gold_index) for every gold item.
    """
    cands = sorted(
        ((key(p, g), i, j) for i, p in enumerate(pred) for j, g in enumerate(gold)), key=lambda t: (-t[0], t[1], t[2])
    )
    used_p, used_g, out = set(), set(), {}
    for s, i, j in cands:
        if s <= threshold or i in used_p or j in used_g:
            continue
        used_p.add(i)
        used_g.add(j)
        out[j] = i
    return [(out.get(j), j) for j in range(len(gold))]


# --------------------------------------------------------------------- ranking


def dcg(gains: Sequence[float]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at_k(ranked_ids: Sequence[Hashable], grades: Dict[Hashable, float], k: int) -> float:
    """NDCG@k with exponential gain. Unknown ids have grade 0. Ideal uses all graded ids."""
    gains = [grades.get(i, 0) for i in list(ranked_ids)[:k]]
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = dcg(ideal)
    return dcg(gains) / idcg if idcg > 0 else 0.0


def _avg_ranks(values: Sequence[float]) -> List[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        r = (i + j) / 2 + 1
        for t in range(i, j + 1):
            ranks[order[t]] = r
        i = j + 1
    return ranks


def _pearson(x: Sequence[float], y: Sequence[float]) -> Optional[float]:
    n = len(x)
    if n < 2:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def spearman(rank_a: Dict[Hashable, float], rank_b: Dict[Hashable, float]) -> Optional[float]:
    """Spearman rho over the common keys of two score dicts (higher = better in both;
    pass negative ranks if you have rank positions). Ties get average ranks."""
    keys = sorted(set(rank_a) & set(rank_b), key=str)
    if len(keys) < 2:
        return None
    return _pearson(_avg_ranks([rank_a[k] for k in keys]), _avg_ranks([rank_b[k] for k in keys]))


def kendall_tau_b(rank_a: Dict[Hashable, float], rank_b: Dict[Hashable, float]) -> Optional[float]:
    """Kendall tau-b over the common keys (handles ties in either variable)."""
    keys = sorted(set(rank_a) & set(rank_b), key=str)
    conc = disc = ties_a = ties_b = 0
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            da = rank_a[keys[i]] - rank_a[keys[j]]
            db = rank_b[keys[i]] - rank_b[keys[j]]
            if da == 0 and db == 0:
                continue
            if da == 0:
                ties_a += 1
            elif db == 0:
                ties_b += 1
            elif (da > 0) == (db > 0):
                conc += 1
            else:
                disc += 1
    denom = math.sqrt((conc + disc + ties_a) * (conc + disc + ties_b))
    return (conc - disc) / denom if denom else None


def pairwise_accuracy(pred_order: Sequence[Hashable], grades: Dict[Hashable, float]) -> Optional[float]:
    """Share of pairs with different grades that the predicted order puts the right way round."""
    pos = {c: i for i, c in enumerate(pred_order)}
    ids = [c for c in grades if c in pos]
    ok = total = 0
    for i in range(len(ids)):
        for j in range(i + 1, len(ids)):
            a, b = ids[i], ids[j]
            if grades[a] == grades[b]:
                continue
            total += 1
            better, worse = (a, b) if grades[a] > grades[b] else (b, a)
            ok += pos[better] < pos[worse]
    return ok / total if total else None


def order_to_scores(order: Sequence[Hashable]) -> Dict[Hashable, float]:
    """Ranked list -> score dict where the first item has the highest score."""
    n = len(order)
    return {c: float(n - i) for i, c in enumerate(order)}
