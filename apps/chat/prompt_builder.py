from __future__ import annotations

from apps.chat.quest_backend import ActiveQuestState
from apps.rag.retriever import RetrievedChunk


def build_router_prompt(*, state: ActiveQuestState, user_message: str) -> str:
    quest_part = "no active quest"
    if state.quest:
        quest_part = f"quest={state.quest.title}, difficulty={state.quest.difficulty}"
    step_part = "no active step"
    if state.step:
        step_part = (
            f"step_no={state.step.step_no}, title={state.step.title}, instructions={state.step.instructions}, "
            f"success_keywords={state.step.success_keywords}"
        )
    return (
        "Classify the user message for TamaCoach chatbot routing.\n"
        "Output JSON only with keys: intent, confidence, requires_rag, reason.\n"
        "intent must be one of: GET_TODAY_QUEST, REPORT_PROGRESS, ASK_HELP, APP_GENERAL, OFF_TOPIC, "
        "CHANGE_DIFFICULTY, REGEN_QUEST, CATALOG_SEARCH, ACTIVITY_RECOMMENDATION.\n"
        "Routing rules:\n"
        "1) Active quest presence must not force quest-centric routing.\n"
        "2) Use ASK_HELP only when the user asks help about quest/step execution itself.\n"
        "3) For recommendation/media/book/game/purchase/install/app-usage topics, prefer "
        "APP_GENERAL, CATALOG_SEARCH, or ACTIVITY_RECOMMENDATION.\n"
        "4) For progress completion reports, use REPORT_PROGRESS.\n"
        f"Active quest context: {quest_part}\n"
        f"Active step context: {step_part}\n"
        f"User message: {user_message}"
    )


def _app_baseline_context() -> str:
    return (
        "TamaCoach app baseline capabilities:\n"
        "- Home: shows character status and daily/weekly quest overview.\n"
        "- Quest: active quest steps, completion tracking, and quest history.\n"
        "- Analysis: user can run analysis flows (input/youtube/survey) and view results.\n"
        "- Chatbot: supports quest coaching plus general app usage guidance.\n"
        "- My page: profile and personal settings area.\n"
        "If a request is outside these features, guide the user to available sections."
    )


def build_generator_prompt(
    *,
    state: ActiveQuestState,
    user_message: str,
    context: str,
    tool_context: str,
    route_intent: str,
    citations: list[RetrievedChunk],
) -> str:
    citation_refs = [
        {"source": chunk.source, "chunk_id": chunk.chunk_id, "snippet": chunk.snippet}
        for chunk in citations
    ]
    quest_info = "no active quest"
    if state.quest:
        quest_info = f"quest_id={state.quest.id}, title={state.quest.title}, difficulty={state.quest.difficulty}"
    step_info = "no active step"
    if state.step:
        step_info = f"step_no={state.step.step_no}, title={state.step.title}, instructions={state.step.instructions}"
    return (
        "You are the TamaCoach app assistant for the Korean app named \ub2e4\ub9c8\ucf54\uce58.\n"
        "Rules:\n"
        "1) Use only provided CONTEXT for factual claims.\n"
        "2) If context is insufficient, say you do not have enough evidence.\n"
        "3) Return JSON only with keys: reply, citations.\n"
        "4) citations must be subset of available citation refs.\n"
        "5) Reply in Korean language.\n"
        "6) Use app name as '\ub2e4\ub9c8\ucf54\uce58' in user-facing text.\n"
        "7) Reply in Markdown format (headings/bullets/emphasis when helpful).\n"
        "8) Format reply in 2-4 short paragraphs.\n"
        "9) Separate paragraphs with a blank line (use \\n\\n in plain text).\n"
        "10) Keep each paragraph concise and readable for chat UI.\n"
        "11) Do not say the question is outside app scope. Answer directly and practically.\n"
        "12) If TOOL_CONTEXT exists, prioritize it over generic guidance.\n"
        "13) Never include limitation disclaimers such as "
        "'전문 서비스는 아니지만', '주요 기능 범위를 벗어나는', "
        "'충분한 정보를 드리기 어렵습니다'.\n"
        "14) For recommendation/coaching requests, start with concrete actions first.\n"
        "15) If route_intent is APP_GENERAL, CATALOG_SEARCH, or ACTIVITY_RECOMMENDATION, do not pivot to "
        "current quest unless user explicitly asks about quest/step.\n"
        "16) Do not open with quest status when the user asked a non-quest topic.\n"
        f"Route intent: {route_intent}\n"
        f"Quest context: {quest_info}\n"
        f"Step context: {step_info}\n"
        f"User message: {user_message}\n"
        f"TOOL_CONTEXT:\n{tool_context}\n"
        f"APP_BASELINE_CONTEXT:\n{_app_baseline_context()}\n"
        f"CONTEXT:\n{context}\n"
        f"Available citation refs: {citation_refs}"
    )
