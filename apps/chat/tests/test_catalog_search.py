from __future__ import annotations

from urllib.parse import unquote

from django.test import SimpleTestCase

from apps.chat.tools.catalog import BOOK_CATEGORY, FASHION_CATEGORY, GAME_CATEGORY, MUSIC_CATEGORY, CatalogSearchService


class CatalogSearchServiceTests(SimpleTestCase):
    def test_book_search_returns_fallback_candidates_when_api_empty(self):
        service = CatalogSearchService()
        service._http_get_json = lambda **kwargs: {}  # type: ignore[method-assign]

        items = service.search(category=BOOK_CATEGORY, query="자기개발 책을 찾아줘", limit=3)

        self.assertGreaterEqual(len(items), 1)
        self.assertTrue(all(item.get("provider") == "fallback_catalog" for item in items))

    def test_game_search_returns_fallback_candidates_when_api_empty(self):
        service = CatalogSearchService()
        service._http_get_json = lambda **kwargs: {}  # type: ignore[method-assign]

        items = service.search(category=GAME_CATEGORY, query="힐링 게임 추천해줘", limit=3)

        self.assertGreaterEqual(len(items), 1)
        self.assertTrue(all(item.get("provider") == "fallback_catalog" for item in items))

    def test_fashion_search_returns_product_candidates_and_normalized_query(self):
        service = CatalogSearchService()

        items = service.search(category=FASHION_CATEGORY, query="무신사에서 애슬래저 스타일로 골라줘", limit=3)

        self.assertEqual(len(items), 3)
        self.assertTrue(all(item.get("category") == FASHION_CATEGORY for item in items))
        self.assertTrue(all(item.get("provider") == "musinsa" for item in items))
        self.assertTrue(any("레깅스" in str(item.get("title", "")) for item in items))
        self.assertTrue(any("조거" in str(item.get("title", "")) for item in items))

        decoded_urls = [unquote(str(item.get("source_url", ""))) for item in items]
        self.assertTrue(all("무신사에서" not in url for url in decoded_urls))
        self.assertTrue(all("musinsa" in url for url in decoded_urls))

    def test_fashion_search_removes_personality_phrase_from_query(self):
        service = CatalogSearchService()

        items = service.search(category=FASHION_CATEGORY, query="무신사에서 내 성향에 맞는 아우터 골라줘", limit=3)

        self.assertGreaterEqual(len(items), 1)
        decoded_urls = [unquote(str(item.get("source_url", ""))) for item in items]
        self.assertTrue(all("성향" not in url for url in decoded_urls))
        self.assertTrue(all("맞는" not in url for url in decoded_urls))
        self.assertTrue(any("아우터" in url for url in decoded_urls))

    def test_music_search_returns_link_fallback_when_api_empty(self):
        service = CatalogSearchService()
        service._http_get_json = lambda **kwargs: {}  # type: ignore[method-assign]

        items = service.search(category=MUSIC_CATEGORY, query="집중할 때 들을 노래 추천해줘", limit=3)

        self.assertGreaterEqual(len(items), 1)
        self.assertTrue(all(item.get("category") == MUSIC_CATEGORY for item in items))
        providers = [str(item.get("provider", "")) for item in items]
        self.assertTrue(any(provider in {"youtube_music", "spotify", "melon", "apple_music"} for provider in providers))
