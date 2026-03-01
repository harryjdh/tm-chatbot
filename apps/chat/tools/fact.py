from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import quote, quote_plus
from urllib.request import Request, urlopen

try:
    from langchain_core.tools import tool

    _LANGCHAIN_TOOL_AVAILABLE = True
except Exception:  # pragma: no cover - optional runtime dependency
    _LANGCHAIN_TOOL_AVAILABLE = False

    def tool(*_args, **_kwargs):  # type: ignore[no-redef]
        def _decorator(func):
            return func

        return _decorator

from django.conf import settings

from apps.chat.tools.web import WebSearchService

logger = logging.getLogger(__name__)


class MediaFactSearchService:
    def __init__(self, *, enabled: bool | None = None, timeout_sec: float | None = None) -> None:
        self.enabled = (
            bool(enabled)
            if enabled is not None
            else bool(getattr(settings, "CHAT_FACT_SEARCH_ENABLED", True))
        )
        self.provider = str(getattr(settings, "CHAT_FACT_SEARCH_PROVIDER", "wikipedia") or "").strip().lower()
        if timeout_sec is not None:
            self.timeout_sec = float(timeout_sec)
        else:
            self.timeout_sec = float(getattr(settings, "CHAT_FACT_SEARCH_TIMEOUT_SEC", 3.0))
        self.web_search = WebSearchService()

    def lookup(self, *, topic: str) -> dict[str, str] | None:
        if not self.enabled:
            return None
        normalized_topic = " ".join(str(topic or "").split()).strip()
        if not normalized_topic:
            return None

        if self.provider == "tavily":
            tavily_result = self._lookup_with_tavily(topic=normalized_topic)
            if tavily_result is not None:
                return tavily_result

        for lang in ("ko", "en"):
            title = self._search_title(topic=normalized_topic, lang=lang)
            if not title:
                continue
            summary = self._fetch_summary(title=title, lang=lang)
            if summary is not None:
                return summary
        return None

    def _lookup_with_tavily(self, *, topic: str) -> dict[str, str] | None:
        rows = self.web_search.search(query=topic, category="general", limit=3)
        if not rows:
            return None

        top = rows[0]
        title = str(top.get("title", "")).strip() or topic
        source_url = str(top.get("url", "")).strip()
        summary = " ".join(str(top.get("snippet", "")).split()).strip()
        source = str(top.get("source", "")).strip()
        if not source_url:
            return None
        if not summary:
            summary = "검색 결과 요약은 짧을 수 있어요. 출처 링크에서 상세 내용을 확인해 주세요."

        return {
            "title": title,
            "summary": summary,
            "source_url": source_url,
            "provider": f"tavily:{source}" if source else "tavily",
        }

    def _search_title(self, *, topic: str, lang: str) -> str:
        url = (
            f"https://{lang}.wikipedia.org/w/api.php?"
            f"action=opensearch&search={quote_plus(topic)}&limit=1&namespace=0&format=json"
        )
        payload = self._http_get_json(url=url)
        if not isinstance(payload, list) or len(payload) < 2:
            return ""
        titles = payload[1]
        if not isinstance(titles, list) or not titles:
            return ""
        return str(titles[0] or "").strip()

    def _fetch_summary(self, *, title: str, lang: str) -> dict[str, str] | None:
        encoded_title = quote(title, safe="")
        url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{encoded_title}"
        payload = self._http_get_json(url=url)
        if not isinstance(payload, dict):
            return None

        extract = str(payload.get("extract") or "").strip()
        page_title = str(payload.get("title") or title).strip()
        source_url = ""
        content_urls = payload.get("content_urls")
        if isinstance(content_urls, dict):
            desktop = content_urls.get("desktop")
            if isinstance(desktop, dict):
                source_url = str(desktop.get("page") or "").strip()
        if not extract:
            return None

        return {
            "title": page_title,
            "summary": extract,
            "source_url": source_url,
            "provider": f"wikipedia_{lang}",
        }

    def _http_get_json(self, *, url: str) -> object:
        request_obj = Request(
            url=url,
            method="GET",
            headers={
                "Accept": "application/json",
                "User-Agent": "tamacoach-chatbot/1.0",
            },
        )
        try:
            with urlopen(request_obj, timeout=self.timeout_sec) as response:
                payload = response.read().decode("utf-8")
        except Exception as exc:
            logger.warning("Media fact search request failed: %s", exc)
            return {}
        if not payload:
            return {}
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("Media fact search response is not valid JSON")
            return {}


@tool("media_fact_lookup_tool")
def media_fact_lookup_tool(topic: str) -> dict[str, str]:
    """
    Lookup validated media fact summary by topic.
    Returns empty dict when no verified source is found.
    """
    service = MediaFactSearchService()
    result = service.lookup(topic=str(topic or ""))
    return result or {}


def build_langchain_fact_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [media_fact_lookup_tool]


__all__ = [
    "MediaFactSearchService",
    "media_fact_lookup_tool",
    "build_langchain_fact_tools",
]
