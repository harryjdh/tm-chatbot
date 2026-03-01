from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.chat.tools.fact import MediaFactSearchService


@override_settings(
    CHAT_FACT_SEARCH_ENABLED=True,
    CHAT_FACT_SEARCH_PROVIDER="tavily",
    CHAT_WEB_SEARCH_ENABLED=True,
    CHAT_WEB_SEARCH_PROVIDER="tavily",
    CHAT_WEB_SEARCH_TAVILY_API_KEY="test-key",
)
class MediaFactSearchTavilyTests(SimpleTestCase):
    def test_lookup_uses_tavily_when_configured(self):
        service = MediaFactSearchService()
        rows = [
            {
                "title": "전지적 독자 시점",
                "url": "https://example.com/omniscient-reader",
                "snippet": "웹소설 원작으로 시작해 웹툰, 영화로 확장된 한국 판타지 IP.",
                "source": "example.com",
            }
        ]

        with patch.object(service.web_search, "search", return_value=rows):
            result = service.lookup(topic="전지적 독자 시점 무슨 내용이야?")

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["title"], "전지적 독자 시점")
        self.assertIn("한국 판타지", result["summary"])
        self.assertEqual(result["source_url"], "https://example.com/omniscient-reader")
        self.assertEqual(result["provider"], "tavily:example.com")

    def test_lookup_falls_back_to_wikipedia_when_tavily_empty(self):
        service = MediaFactSearchService()
        summary_result = {
            "title": "Solo Leveling",
            "summary": "A Korean fantasy web novel and webtoon franchise.",
            "source_url": "https://en.wikipedia.org/wiki/Solo_Leveling",
            "provider": "wikipedia_en",
        }

        with (
            patch.object(service.web_search, "search", return_value=[]),
            patch.object(service, "_search_title", return_value="Solo Leveling"),
            patch.object(service, "_fetch_summary", return_value=summary_result),
        ):
            result = service.lookup(topic="Solo Leveling plot")

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["title"], "Solo Leveling")
        self.assertTrue(result["provider"].startswith("wikipedia_"))
