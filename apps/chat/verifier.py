from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence


class StepLike(Protocol):
    instructions: str
    success_keywords: Sequence[str]


class VerifierLLM(Protocol):
    def verify_step_completion(self, step: Any, user_message: str) -> dict[str, Any]:
        ...


@dataclass(slots=True)
class VerificationResult:
    should_update: bool
    is_completed: bool
    score: float
    reason: str
    rule_applied: bool


class QuestVerifier:
    completion_keywords = ("done", "completed", "finish", "finished")
    negative_keywords = ("not yet", "not done", "fail", "failed")

    def verify(
        self,
        *,
        intent: str,
        step: StepLike | None,
        user_message: str,
        llm: VerifierLLM | None = None,
    ) -> VerificationResult:
        if intent != "REPORT_PROGRESS" or step is None:
            return VerificationResult(
                should_update=False,
                is_completed=False,
                score=0.0,
                reason="No progress report intent",
                rule_applied=True,
            )

        lowered = user_message.lower()
        for token in self.negative_keywords:
            if token in lowered:
                return VerificationResult(
                    should_update=True,
                    is_completed=False,
                    score=0.0,
                    reason="Rule-based negative signal detected",
                    rule_applied=True,
                )

        keyword_result = self._rule_by_keywords(step, lowered)
        if keyword_result is not None:
            return keyword_result

        if llm is None:
            return VerificationResult(
                should_update=True,
                is_completed=False,
                score=0.1,
                reason="No rule match and no LLM fallback",
                rule_applied=True,
            )

        llm_result = llm.verify_step_completion(step=step, user_message=user_message)
        return VerificationResult(
            should_update=True,
            is_completed=bool(llm_result.get("is_completed", False)),
            score=float(llm_result.get("score", 0.0)),
            reason=str(llm_result.get("reason", "LLM verification")),
            rule_applied=False,
        )

    def _rule_by_keywords(self, step: StepLike, lowered_message: str) -> VerificationResult | None:
        configured = [str(item).lower() for item in step.success_keywords if str(item).strip()]
        if configured and all(token in lowered_message for token in configured):
            return VerificationResult(
                should_update=True,
                is_completed=True,
                score=1.0,
                reason="All success keywords matched",
                rule_applied=True,
            )

        if any(token in lowered_message for token in self.completion_keywords):
            return VerificationResult(
                should_update=True,
                is_completed=True,
                score=0.7,
                reason="Completion keyword matched",
                rule_applied=True,
            )
        return None
