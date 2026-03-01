from __future__ import annotations

from typing import Any

from apps.chat.tools.action import build_langchain_action_tools
from apps.chat.tools.catalog import build_langchain_catalog_tools
from apps.chat.tools.context import build_langchain_context_tools
from apps.chat.tools.fact import build_langchain_fact_tools
from apps.chat.tools.web import build_langchain_web_tools


def build_langchain_toolset() -> dict[str, list[Any]]:
    return {
        "action": build_langchain_action_tools(),
        "catalog": build_langchain_catalog_tools(),
        "context": build_langchain_context_tools(),
        "fact": build_langchain_fact_tools(),
        "web": build_langchain_web_tools(),
    }
