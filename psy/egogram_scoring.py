from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from django.conf import settings


DIMENSIONS = ("CP", "NP", "A", "FC", "AC")


@dataclass(frozen=True)
class EgogramScoreResult:
    scores: dict[str, int]
    grades: dict[str, str]
    type_code: str


_rubric_cache: dict[tuple[str, str], dict[str, tuple[int, int]]] | None = None


def _normalize_gender(gender: str | None) -> str:
    if not gender:
        return "남자"
    g = gender.strip().lower()
    if g in {"male", "m", "남", "남자"}:
        return "남자"
    if g in {"female", "f", "여", "여자"}:
        return "여자"
    return "남자"


def _load_rubric() -> dict[tuple[str, str], dict[str, tuple[int, int]]]:
    global _rubric_cache
    if _rubric_cache is not None:
        return _rubric_cache

    path = Path(getattr(settings, "BASE_DIR", Path("."))) / "docs" / "egogram_rubric.csv"
    if not path.exists():
        raise FileNotFoundError(str(path))

    rubric: dict[tuple[str, str], dict[str, tuple[int, int]]] = {}

    def parse_range(value: str) -> tuple[int, int]:
        part = value.replace(" ", "")
        lo_s, hi_s = part.split("~", 1)
        return (int(lo_s), int(hi_s))

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            dim = (row.get("구분") or "").strip()
            gender = (row.get("성별") or "").strip()
            if not dim or not gender:
                continue
            key = (dim, gender)
            rubric[key] = {
                "A": parse_range(row.get("A", "")),
                "B": parse_range(row.get("B", "")),
                "C": parse_range(row.get("C", "")),
            }

    _rubric_cache = rubric
    return rubric


def score_answers(*, answers: list[dict[str, Any]], gender: str | None) -> EgogramScoreResult:
    scores = {d: 0 for d in DIMENSIONS}

    for item in answers:
        qid = int(item["questionId"])
        value = int(item["value"])

        dim = (item.get("dimension") or "").strip()
        order_index = int(item.get("orderIndex") or 0)
        reverse_scored = bool(item.get("reverseScored") or False)

        if not dim:
            # Fallback to order_index or questionId ranges (PoC assumption).
            base = order_index or qid
            if base < 1 or base > 50:
                continue
            if base <= 10:
                dim = "CP"
            elif base <= 20:
                dim = "NP"
            elif base <= 30:
                dim = "A"
            elif base <= 40:
                dim = "FC"
            else:
                dim = "AC"

        if dim not in scores:
            continue

        if reverse_scored:
            # assumes 1..5
            value = 6 - value

        scores[dim] += value

    rubric = _load_rubric()
    gender_key = _normalize_gender(gender)

    grades: dict[str, str] = {}
    for dim in DIMENSIONS:
        ranges = rubric.get((dim, gender_key))
        if not ranges:
            grades[dim] = "B"
            continue
        s = scores[dim]
        grade = "B"
        for g, (lo, hi) in ranges.items():
            if lo <= s <= hi:
                grade = g
                break
        grades[dim] = grade

    type_code = "".join(grades[d] for d in DIMENSIONS)
    return EgogramScoreResult(scores=scores, grades=grades, type_code=type_code)
