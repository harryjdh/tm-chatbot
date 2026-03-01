from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.result_rerank import rerank_catalog_items


class ResultRerankTests(SimpleTestCase):
    def test_rerank_prefers_musinsa_provider(self):
        items = [
            {
                "title": "조거 팬츠",
                "subtitle": "29CM",
                "summary": "애슬레저 룩",
                "source_url": "https://www.29cm.co.kr/search?keyword=%EC%A1%B0%EA%B1%B0",
                "provider": "29cm",
            },
            {
                "title": "레깅스",
                "subtitle": "무신사",
                "summary": "애슬레저 룩",
                "source_url": "https://www.musinsa.com/search/musinsa/integration?q=%EB%A0%88%EA%B9%85%EC%8A%A4",
                "provider": "musinsa",
            },
        ]
        reranked = rerank_catalog_items(
            items=items,
            user_message="무신사 애슬레저 추천",
            category="fashion",
            preferred_provider="musinsa",
            top_k=2,
        )
        self.assertEqual(reranked[0].get("provider"), "musinsa")

    def test_rerank_removes_duplicate_urls(self):
        items = [
            {
                "title": "A",
                "subtitle": "",
                "summary": "",
                "source_url": "https://www.musinsa.com/item/1",
                "provider": "musinsa",
            },
            {
                "title": "B",
                "subtitle": "",
                "summary": "",
                "source_url": "https://www.musinsa.com/item/1",
                "provider": "musinsa",
            },
        ]
        reranked = rerank_catalog_items(items=items, user_message="무신사", category="fashion", top_k=5)
        self.assertEqual(len(reranked), 1)
