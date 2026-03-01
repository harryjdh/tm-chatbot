from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from apps.chat.tools.catalog import (
    BOOK_CATEGORY,
    MUSIC_CATEGORY,
    catalog_search_tool,
    fashion_catalog_tool,
    infer_catalog_category_tool,
)
from apps.chat.tools.fact import media_fact_lookup_tool
from apps.chat.intent_gate import intent_gate_tool
from apps.chat.result_rerank import rerank_catalog_items_tool
from apps.chat.tools.web import web_search_tool


class ToolWrapperTests(SimpleTestCase):
    def test_infer_catalog_category_tool(self):
        self.assertEqual(infer_catalog_category_tool.invoke({"message": "book recommendation"}), BOOK_CATEGORY)
        self.assertEqual(infer_catalog_category_tool.invoke({"message": "집중할 때 들을 음악 추천"}), MUSIC_CATEGORY)

    def test_catalog_search_tool_calls_service(self):
        expected = [
            {
                "category": "book",
                "title": "Atomic Habits",
                "subtitle": "James Clear",
                "summary": "habit building",
                "source_url": "https://example.com/book",
                "provider": "test_provider",
            }
        ]
        with patch("apps.chat.tools.catalog.CatalogSearchService.search", return_value=expected) as mocked:
            result = catalog_search_tool.invoke({"category": "book", "query": "habit", "limit": 3})

        mocked.assert_called_once_with(category="book", query="habit", limit=3)
        self.assertEqual(result, expected)

    def test_media_fact_lookup_tool_calls_service(self):
        expected = {
            "title": "Interstellar",
            "summary": "science fiction film",
            "source_url": "https://example.com/interstellar",
            "provider": "wikipedia_en",
        }
        with patch("apps.chat.tools.fact.MediaFactSearchService.lookup", return_value=expected) as mocked:
            result = media_fact_lookup_tool.invoke({"topic": "Interstellar"})

        mocked.assert_called_once_with(topic="Interstellar")
        self.assertEqual(result, expected)

    def test_web_search_tool_calls_service(self):
        expected_items = [
            {
                "title": "fashion recommendation",
                "url": "https://www.musinsa.com/",
                "snippet": "fashion search result",
                "source": "www.musinsa.com",
            }
        ]
        with patch("apps.chat.tools.web.WebSearchService.search", return_value=expected_items) as mocked:
            result = web_search_tool.invoke({"query": "fashion recommendation", "category": "fashion", "limit": 3})

        mocked.assert_called_once_with(query="fashion recommendation", category="fashion", limit=3)
        self.assertEqual(result.get("category"), "fashion")
        self.assertEqual(result.get("items"), expected_items)

    def test_intent_gate_tool_for_fashion(self):
        result = intent_gate_tool.invoke(
            {
                "user_message": "무신사에서 내 성향에 맞는 옷 골라줘",
                "routed_intent": "APP_GENERAL",
                "catalog_category": "fashion",
                "wants_personal_recommendation": True,
            }
        )
        self.assertEqual(result.get("intent"), "CATALOG_SEARCH")
        self.assertEqual(result.get("category"), "fashion")

    def test_rerank_catalog_items_tool_prefers_provider(self):
        items = [
            {
                "title": "jogger pants candidate",
                "subtitle": "29CM",
                "summary": "athleisure style",
                "source_url": "https://www.29cm.co.kr/search?keyword=jogger",
                "provider": "29cm",
            },
            {
                "title": "leggings candidate",
                "subtitle": "musinsa",
                "summary": "athleisure style",
                "source_url": "https://www.musinsa.com/search/musinsa/integration?q=leggings",
                "provider": "musinsa",
            },
        ]
        result = rerank_catalog_items_tool.invoke(
            {
                "items": items,
                "user_message": "무신사 애슬레저 추천",
                "category": "fashion",
                "preferred_provider": "musinsa",
                "top_k": 2,
            }
        )
        reranked_items = result.get("items", [])
        self.assertTrue(isinstance(reranked_items, list) and len(reranked_items) >= 1)
        self.assertEqual(reranked_items[0].get("provider"), "musinsa")

    def test_fashion_catalog_tool_returns_structured_payload(self):
        result = fashion_catalog_tool.invoke(
            {
                "user_message": "내 성향에 맞는 옷 추천",
                "style": "애슬레저",
                "brand": "musinsa",
                "limit": 3,
            }
        )
        self.assertEqual(result.get("category"), "fashion")
        self.assertEqual(result.get("brand"), "musinsa")
        items = result.get("items", [])
        self.assertTrue(isinstance(items, list) and len(items) >= 1)
