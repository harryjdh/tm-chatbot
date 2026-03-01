from __future__ import annotations

import json
import logging
import re
from html import unescape
from typing import Any
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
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

logger = logging.getLogger(__name__)


class WebSearchService:
    def __init__(self) -> None:
        self.enabled = bool(getattr(settings, "CHAT_WEB_SEARCH_ENABLED", False))
        self.timeout_sec = float(getattr(settings, "CHAT_WEB_SEARCH_TIMEOUT_SEC", 4.0))
        self.max_results = int(getattr(settings, "CHAT_WEB_SEARCH_MAX_RESULTS", 5))
        self.provider = str(getattr(settings, "CHAT_WEB_SEARCH_PROVIDER", "duckduckgo") or "").strip().lower()
        self.base_url = str(getattr(settings, "CHAT_WEB_SEARCH_BASE_URL", "https://duckduckgo.com/html/")).strip()
        self.allowed_domains = [
            str(item).strip().lower() for item in getattr(settings, "CHAT_WEB_SEARCH_ALLOWED_DOMAINS", []) if str(item).strip()
        ]
        self.tavily_api_url = str(getattr(settings, "CHAT_WEB_SEARCH_TAVILY_API_URL", "https://api.tavily.com/search") or "").strip()
        self.tavily_api_key = str(getattr(settings, "CHAT_WEB_SEARCH_TAVILY_API_KEY", "") or "").strip()
        self.tavily_search_depth = str(getattr(settings, "CHAT_WEB_SEARCH_TAVILY_SEARCH_DEPTH", "basic") or "").strip().lower()
        self.tavily_topic = str(getattr(settings, "CHAT_WEB_SEARCH_TAVILY_TOPIC", "general") or "").strip().lower()
        self.tavily_include_answer = bool(getattr(settings, "CHAT_WEB_SEARCH_TAVILY_INCLUDE_ANSWER", False))

    def search(self, *, query: str, category: str = "general", limit: int | None = None) -> list[dict[str, str]]:
        if not self.enabled:
            return []

        normalized_query = re.sub(r"\s+", " ", str(query or "").strip())
        if not normalized_query:
            return []

        safe_limit = max(1, min(int(limit or self.max_results), 10))
        final_query = self._build_query(query=normalized_query, category=category)

        if self.provider == "tavily":
            tavily_results = self._search_tavily(query=final_query, category=category, limit=safe_limit)
            if tavily_results:
                return tavily_results[:safe_limit]
            logger.info("Tavily search returned no rows; falling back to DuckDuckGo")

        return self._search_duckduckgo(query=final_query, limit=safe_limit)

    def _build_query(self, *, query: str, category: str) -> str:
        normalized_category = str(category or "").strip().lower()
        lowered_query = str(query or "").lower()
        # Keep hand-crafted site queries intact (e.g. site:musinsa.com/products ...).
        if "site:" in lowered_query:
            return query
        if normalized_category == "fashion":
            return f"{query} 패션 브랜드 코디"
        if normalized_category == "music":
            return f"{query} 공식 음원 스트리밍"
        return query

    def _search_tavily(self, *, query: str, category: str, limit: int) -> list[dict[str, str]]:
        if not self.tavily_api_url:
            logger.warning("CHAT_WEB_SEARCH_TAVILY_API_URL is empty; Tavily search skipped")
            return []
        if not self.tavily_api_key:
            logger.warning("CHAT_WEB_SEARCH_TAVILY_API_KEY is empty; Tavily search skipped")
            return []

        include_domains = self.allowed_domains if self.allowed_domains else None
        payload: dict[str, object] = {
            "query": query,
            "search_depth": self.tavily_search_depth or "basic",
            "topic": self._resolve_tavily_topic(category),
            "max_results": limit,
            "include_answer": self.tavily_include_answer,
        }
        if include_domains:
            payload["include_domains"] = include_domains

        response = self._http_post_json(url=self.tavily_api_url, payload=payload)
        raw_results = response.get("results", [])
        if not isinstance(raw_results, list):
            return []

        results: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        for row in raw_results:
            if not isinstance(row, dict):
                continue
            url = str(row.get("url") or "").strip()
            if not url or url in seen_urls:
                continue
            title = str(row.get("title") or "").strip() or url
            snippet = str(row.get("content") or row.get("snippet") or "").strip()
            source = self._extract_domain(url)
            results.append({"title": title, "url": url, "snippet": snippet, "source": source})
            seen_urls.add(url)
            if len(results) >= limit:
                break
        return results

    def _search_duckduckgo(self, *, query: str, limit: int) -> list[dict[str, str]]:
        search_url = f"{self.base_url}?q={quote_plus(query)}"
        html = self._http_get_text(url=search_url)
        if not html:
            return []

        results = self._parse_duckduckgo_results(html=html, limit=limit * 2)
        if self.allowed_domains:
            results = [item for item in results if self._is_allowed_domain(item.get("url", ""))]
        return results[:limit]

    def _http_post_json(self, *, url: str, payload: dict[str, object]) -> dict[str, object]:
        request_obj = Request(
            url=url,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.tavily_api_key}",
                "User-Agent": "tamacoach-chatbot/1.0",
            },
        )
        try:
            with urlopen(request_obj, timeout=self.timeout_sec) as response:
                body = response.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            logger.warning("Tavily request failed: %s", exc)
            return {}
        if not body:
            return {}
        try:
            decoded = json.loads(body)
        except json.JSONDecodeError:
            logger.warning("Tavily response is not valid JSON")
            return {}
        return decoded if isinstance(decoded, dict) else {}

    def _http_get_text(self, *, url: str) -> str:
        request_obj = Request(
            url=url,
            method="GET",
            headers={
                "Accept": "text/html,application/xhtml+xml",
                "User-Agent": "tamacoach-chatbot/1.0",
            },
        )
        try:
            with urlopen(request_obj, timeout=self.timeout_sec) as response:
                return response.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            logger.warning("Web search request failed: %s", exc)
            return ""

    @staticmethod
    def _parse_duckduckgo_results(*, html: str, limit: int) -> list[dict[str, str]]:
        pattern = re.compile(
            r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<title>.*?)</a>',
            flags=re.IGNORECASE | re.DOTALL,
        )
        snippet_pattern = re.compile(
            r'<(?:a|div)[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(?P<snippet>.*?)</(?:a|div)>',
            flags=re.IGNORECASE | re.DOTALL,
        )

        results: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        for match in pattern.finditer(html):
            href = str(match.group("href") or "").strip()
            raw_title = str(match.group("title") or "").strip()
            url = WebSearchService._extract_real_url(href)
            title = WebSearchService._strip_html(raw_title)
            if not url or not title:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)

            snippet = ""
            nearby = html[match.end() : match.end() + 1000]
            snippet_match = snippet_pattern.search(nearby)
            if snippet_match:
                snippet = WebSearchService._strip_html(str(snippet_match.group("snippet") or ""))

            source = urlparse(url).netloc.lower().strip()
            results.append(
                {
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                    "source": source,
                }
            )
            if len(results) >= limit:
                break
        return results

    @staticmethod
    def _extract_real_url(href: str) -> str:
        value = str(href or "").strip()
        if not value:
            return ""
        if value.startswith("//"):
            return f"https:{value}"
        if value.startswith("http://") or value.startswith("https://"):
            return value
        if value.startswith("/l/?"):
            parsed = urlparse(value)
            query = parse_qs(parsed.query)
            uddg = query.get("uddg", [""])[0]
            return unquote(uddg).strip()
        return ""

    @staticmethod
    def _strip_html(value: str) -> str:
        text = re.sub(r"<[^>]+>", " ", str(value or ""))
        text = unescape(text)
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _is_allowed_domain(self, url: str) -> bool:
        domain = urlparse(str(url or "")).netloc.lower().strip()
        if not domain:
            return False
        return any(domain == allowed or domain.endswith(f".{allowed}") for allowed in self.allowed_domains)

    @staticmethod
    def _resolve_tavily_topic(category: str) -> str:
        normalized = str(category or "").strip().lower()
        if normalized in {"news", "finance"}:
            return normalized
        return "general"

    @staticmethod
    def _extract_domain(url: str) -> str:
        parsed = urlparse(str(url or ""))
        domain = parsed.netloc.lower().strip()
        if domain.startswith("www."):
            domain = domain[4:]
        return domain


@tool("web_search_tool")
def web_search_tool(query: str, category: str = "general", limit: int = 5) -> dict[str, Any]:
    """
    POC web search tool.
    Returns search items with title/url/snippet/source.
    """
    service = WebSearchService()
    items = service.search(query=str(query or ""), category=str(category or "general"), limit=int(limit or 5))
    return {
        "query": str(query or ""),
        "category": str(category or "general"),
        "items": items,
    }


def build_langchain_web_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [web_search_tool]


__all__ = [
    "WebSearchService",
    "web_search_tool",
    "build_langchain_web_tools",
]
