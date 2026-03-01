from django.core.management.base import BaseCommand

import csv
from pathlib import Path

from psy.models import PsyQuestion


DEFAULT_QUESTIONS = [
    "나는 새로운 사람을 만나는 것을 즐긴다.",
    "나는 계획을 세우기보다 즉흥적으로 행동하는 편이다.",
    "나는 스트레스를 받으면 쉽게 피로해진다.",
    "나는 팀에서 의견을 적극적으로 말하는 편이다.",
    "나는 혼자 있는 시간도 중요하게 생각한다.",
]


class Command(BaseCommand):
    help = "Seed 50 psy questions (PoC)"

    def handle(self, *args, **options):
        if PsyQuestion.objects.exists():
            self.stdout.write(self.style.WARNING("PsyQuestion already exists; skipping"))
            return

        csv_path = Path("docs") / "egogram_questions.csv"
        csv_rows: list[dict[str, str]] = []
        if csv_path.exists():
            with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f)
                if not reader.fieldnames or "order_index" not in reader.fieldnames or "text" not in reader.fieldnames:
                    raise ValueError(f"Unexpected CSV headers: {reader.fieldnames}")
                for row in reader:
                    if not row:
                        continue
                    order_index = (row.get("order_index") or "").strip()
                    dimension = (row.get("dimension") or "").strip()
                    text = (row.get("text") or "").strip()
                    reverse_scored = (row.get("reverse_scored") or "0").strip()
                    if not order_index or not text:
                        continue
                    csv_rows.append(
                        {
                            "order_index": order_index,
                            "dimension": dimension,
                            "text": text,
                            "reverse_scored": reverse_scored,
                        }
                    )

        questions_text: list[str] = []
        reverse_flags: list[bool] = []
        dimensions: list[str] = []
        if csv_rows:
            csv_rows.sort(key=lambda r: int(r["order_index"]))
            if len(csv_rows) != 50 or [int(r["order_index"]) for r in csv_rows] != list(range(1, 51)):
                raise ValueError("egogram_questions.csv must contain exactly 50 rows with order_index 1..50")
            for r in csv_rows:
                questions_text.append(r["text"])
                reverse_flags.append(r["reverse_scored"] in {"1", "true", "True", "TRUE", "yes", "YES"})
                dimensions.append((r.get("dimension") or "").strip())

        docs_path = Path("docs") / "egogram_questions.txt"
        if not questions_text and docs_path.exists():
            lines = docs_path.read_text(encoding="utf-8").splitlines()
            for line in lines:
                s = line.strip()
                if not s:
                    continue
                # Lines like "1. 질문..." only.
                if "." in s:
                    left, right = s.split(".", 1)
                    if left.strip().isdigit() and right.strip():
                        questions_text.append(right.strip())
            if len(questions_text) >= 50:
                questions_text = questions_text[:50]
                reverse_flags = [False] * 50
                dimensions = [""] * 50
            else:
                questions_text = []
                reverse_flags = []
                dimensions = []

        questions = []
        for i in range(1, 51):
            if questions_text:
                text = questions_text[i - 1]
                reverse = reverse_flags[i - 1] if reverse_flags else False
                dim = dimensions[i - 1] if dimensions else ""
            else:
                text = DEFAULT_QUESTIONS[(i - 1) % len(DEFAULT_QUESTIONS)]
                reverse = False
                dim = ""

            if not dim:
                if i <= 10:
                    dim = "CP"
                elif i <= 20:
                    dim = "NP"
                elif i <= 30:
                    dim = "A"
                elif i <= 40:
                    dim = "FC"
                else:
                    dim = "AC"

            questions.append(
                PsyQuestion(
                    code=f"{dim}:{i}",
                    text=text,
                    order_index=i,
                    scale_min=1,
                    scale_max=5,
                    reverse_scored=reverse,
                )
            )

        PsyQuestion.objects.bulk_create(questions)
        self.stdout.write(self.style.SUCCESS(f"Seeded {len(questions)} psy questions"))
