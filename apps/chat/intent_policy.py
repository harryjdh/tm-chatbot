from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

EvidenceMode = Literal[
    "RAG_ONLY",
    "TOOL_ONLY",
    "RAG_THEN_TOOL",
    "TOOL_THEN_RAG",
    "LLM_ONLY",
]


@dataclass(frozen=True, slots=True)
class IntentPolicy:
    intent: str
    requires_rag: bool
    update_progress: bool
    tool: str = "none"  # one of: none, catalog, profile
    allow_without_active_quest: bool = True
    evidence_mode: EvidenceMode = "LLM_ONLY"


DEFAULT_INTENT_POLICY = IntentPolicy(
    intent="OFF_TOPIC",
    requires_rag=False,
    update_progress=False,
    tool="none",
    allow_without_active_quest=True,
    evidence_mode="LLM_ONLY",
)


INTENT_POLICIES: dict[str, IntentPolicy] = {
    "GET_TODAY_QUEST": IntentPolicy(
        intent="GET_TODAY_QUEST",
        requires_rag=False,
        update_progress=False,
        tool="none",
        allow_without_active_quest=False,
        evidence_mode="LLM_ONLY",
    ),
    "REPORT_PROGRESS": IntentPolicy(
        intent="REPORT_PROGRESS",
        requires_rag=False,
        update_progress=True,
        tool="none",
        allow_without_active_quest=False,
        evidence_mode="LLM_ONLY",
    ),
    "ASK_HELP": IntentPolicy(
        intent="ASK_HELP",
        requires_rag=True,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="RAG_ONLY",
    ),
    "APP_GENERAL": IntentPolicy(
        intent="APP_GENERAL",
        requires_rag=True,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="RAG_THEN_TOOL",
    ),
    "OFF_TOPIC": IntentPolicy(
        intent="OFF_TOPIC",
        requires_rag=False,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="TOOL_THEN_RAG",
    ),
    "CHANGE_DIFFICULTY": IntentPolicy(
        intent="CHANGE_DIFFICULTY",
        requires_rag=False,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="LLM_ONLY",
    ),
    "REGEN_QUEST": IntentPolicy(
        intent="REGEN_QUEST",
        requires_rag=False,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="LLM_ONLY",
    ),
    "CATALOG_SEARCH": IntentPolicy(
        intent="CATALOG_SEARCH",
        requires_rag=False,
        update_progress=False,
        tool="catalog",
        allow_without_active_quest=True,
        evidence_mode="TOOL_ONLY",
    ),
    "ACTIVITY_RECOMMENDATION": IntentPolicy(
        intent="ACTIVITY_RECOMMENDATION",
        requires_rag=False,
        update_progress=False,
        tool="none",
        allow_without_active_quest=True,
        evidence_mode="TOOL_THEN_RAG",
    ),
}


def get_intent_policy(intent: str) -> IntentPolicy:
    normalized = str(intent or "").upper()
    return INTENT_POLICIES.get(normalized, DEFAULT_INTENT_POLICY)


def policy_uses_rag(policy: IntentPolicy) -> bool:
    return policy.evidence_mode in {"RAG_ONLY", "RAG_THEN_TOOL", "TOOL_THEN_RAG"}


def policy_prefers_tools(policy: IntentPolicy) -> bool:
    return policy.evidence_mode in {"TOOL_ONLY", "RAG_THEN_TOOL", "TOOL_THEN_RAG"}
