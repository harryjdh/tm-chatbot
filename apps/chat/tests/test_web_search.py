from __future__ import annotations

from unittest.mock import patch

from django.test import override_settings
from django.test import SimpleTestCase

from apps.chat.tools.web import WebSearchService


class WebSearchServiceTests(SimpleTestCase):
    def test_extract_real_url_from_duckduckgo_redirect(self):
        href = "/l/?kh=-1&uddg=https%3A%2F%2Fwww.musinsa.com%2F"
        self.assertEqual(WebSearchService._extract_real_url(href), "https://www.musinsa.com/")

    def test_parse_duckduckgo_results(self):
        html = """
        <html><body>
          <a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.com%2Fitem1">가을 코디 추천</a>
          <div class="result__snippet">가을 남성 코디 아이템 추천 정리</div>
          <a class="result__a" href="https://shop.example.org/item2">겨울 코트 추천</a>
          <a class="result__snippet">겨울 코트 베스트 브랜드 모음</a>
        </body></html>
        """
        items = WebSearchService._parse_duckduckgo_results(html=html, limit=5)
        self.assertGreaterEqual(len(items), 2)
        self.assertEqual(items[0]["title"], "가을 코디 추천")
        self.assertEqual(items[0]["url"], "https://example.com/item1")
        self.assertIn("가을 남성 코디", items[0]["snippet"])

    def test_build_query_keeps_site_query_unchanged(self):
        service = WebSearchService()
        query = "site:musinsa.com/products 애슬레저 아우터"
        built = service._build_query(query=query, category="fashion")
        self.assertEqual(built, query)


@override_settings(
    CHAT_WEB_SEARCH_ENABLED=True,
    CHAT_WEB_SEARCH_PROVIDER="tavily",
    CHAT_WEB_SEARCH_TAVILY_API_KEY="test-key",
    CHAT_WEB_SEARCH_ALLOWED_DOMAINS=["musinsa.com", "29cm.co.kr"],
)
class WebSearchServiceTavilyTests(SimpleTestCase):
    def test_search_tavily_normalizes_results(self):
        service = WebSearchService()
        payload = {
            "results": [
                {
                    "title": "테크웨어 조거 팬츠 추천",
                    "url": "https://www.musinsa.com/products/1234",
                    "content": "러닝/일상 겸용 가능한 기능성 팬츠",
                }
            ]
        }
        with patch.object(service, "_http_post_json", return_value=payload):
            rows = service.search(query="무신사 조거 팬츠", category="fashion", limit=3)

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "테크웨어 조거 팬츠 추천")
        self.assertEqual(rows[0]["source"], "musinsa.com")
        self.assertIn("기능성 팬츠", rows[0]["snippet"])

    def test_search_tavily_includes_allowed_domains_in_payload(self):
        service = WebSearchService()
        payload = {"results": []}
        with patch.object(service, "_http_post_json", return_value=payload) as mocked_post:
            service.search(query="미니멀 아우터", category="fashion", limit=3)

        sent = mocked_post.call_args.kwargs["payload"]
        self.assertEqual(sent.get("include_domains"), ["musinsa.com", "29cm.co.kr"])


@override_settings(
    CHAT_WEB_SEARCH_ENABLED=True,
    CHAT_WEB_SEARCH_PROVIDER="tavily",
    CHAT_WEB_SEARCH_TAVILY_API_KEY="",
)
class WebSearchServiceTavilyWithoutKeyTests(SimpleTestCase):
    def test_search_tavily_without_key_falls_back_to_duckduckgo(self):
        service = WebSearchService()
        with patch.object(service, "_search_duckduckgo", return_value=[{"title": "x", "url": "https://a", "snippet": "", "source": "a"}]):
            rows = service.search(query="fallback test", category="general", limit=1)
        self.assertEqual(len(rows), 1)
