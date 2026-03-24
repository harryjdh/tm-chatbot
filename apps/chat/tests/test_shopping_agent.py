from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from apps.chat.agents.shopping_agent import ShoppingAgent


class _StubLLMClient:
    def embed_text(self, text: str) -> list[float]:
        _ = text
        return [0.0, 1.0]

    def generate_json(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> dict:
        _ = (prompt, system_prompt, temperature, max_tokens)
        return {}

    def verify_step_completion(self, *, step, user_message: str) -> dict:
        _ = (step, user_message)
        return {"is_completed": False, "score": 0.0, "reason": "stub"}


class ShoppingAgentTests(SimpleTestCase):
    def test_recommend_returns_style_and_product_lines(self):
        agent = ShoppingAgent(llm_client=_StubLLMClient(), enabled=True, use_langchain=False)

        result = agent.recommend(
            user_message="무신사에서 내 성향에 맞는 아우터 골라줘",
            routed_intent="APP_GENERAL",
            catalog_category="fashion",
            wants_personal_recommendation=True,
            personal_context="PERSONAL_ANALYSIS_CONTEXT:\n- summary: INTJ, 실용적, 분석적 성향",
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertIn("추천 스타일", result.reply)
        self.assertIn("브랜드", result.reply)
        self.assertIn("상품명", result.reply)
        self.assertGreaterEqual(len(result.actions), 1)
        self.assertGreaterEqual(len(result.items), 1)

    def test_recommend_returns_none_for_non_fashion(self):
        agent = ShoppingAgent(llm_client=_StubLLMClient(), enabled=True, use_langchain=False)

        result = agent.recommend(
            user_message="오늘 할 습관 추천해줘",
            routed_intent="ACTIVITY_RECOMMENDATION",
            catalog_category="",
            wants_personal_recommendation=True,
            personal_context="",
        )

        self.assertIsNone(result)

    def test_split_brand_product_uses_known_brand(self):
        brand, product = ShoppingAgent._split_brand_product(title="무신사 스탠다드 라이트 윈드브레이커")
        self.assertEqual(brand, "무신사 스탠다드")
        self.assertIn("윈드브레이커", product)

    def test_split_brand_product_avoids_generic_brand_token(self):
        brand, product = ShoppingAgent._split_brand_product(title="여자 애슬레저 스타일 추천")
        self.assertEqual(brand, "무신사")
        self.assertIn("애슬레저", product)

    def test_is_musinsa_product_candidate_filters_editorial_rows(self):
        is_candidate = ShoppingAgent._is_musinsa_product_candidate(
            url="https://www.musinsa.com/products/123456",
            title="여자 애슬레저 코디 추천",
            snippet="트렌드 룩 가이드",
            item_type="아우터",
        )
        self.assertFalse(is_candidate)

    def test_is_musinsa_product_candidate_accepts_goods_row(self):
        is_candidate = ShoppingAgent._is_musinsa_product_candidate(
            url="https://www.musinsa.com/products/123456",
            title="무신사 스탠다드 우먼즈 트랙 자켓",
            snippet="상품 상세",
            item_type="아우터",
        )
        self.assertTrue(is_candidate)

    def test_build_live_product_queries_contains_goods_paths(self):
        queries = ShoppingAgent._build_live_product_queries(
            style_label="애슬레저",
            item_type="아우터",
            user_message="무신사에서 내 성향에 맞는 아우터 추천해줘",
        )
        joined = " ".join(queries)
        self.assertIn("site:musinsa.com/products", joined)
        self.assertIn("site:musinsa.com/app/goods", joined)
        self.assertIn("site:musinsa.com/goods", joined)

    def test_resolve_items_fuses_live_and_catalog_rankings_with_rrf(self):
        agent = ShoppingAgent(llm_client=_StubLLMClient(), enabled=True, use_langchain=False)
        live_candidates = [
            {
                "title": "live first",
                "summary": "",
                "source_url": "https://www.musinsa.com/products/1",
                "provider": "musinsa",
            },
            {
                "title": "live second",
                "summary": "",
                "source_url": "https://www.musinsa.com/products/2",
                "provider": "musinsa",
            },
        ]
        catalog_candidates = [
            {
                "title": "catalog first",
                "summary": "",
                "source_url": "https://www.musinsa.com/products/2",
                "provider": "musinsa",
            },
            {
                "title": "catalog second",
                "summary": "",
                "source_url": "https://www.musinsa.com/products/3",
                "provider": "musinsa",
            },
        ]

        with (
            patch.object(agent, "_search_live_candidates", return_value=live_candidates),
            patch.object(agent, "_resolve_catalog_candidates", return_value=catalog_candidates),
        ):
            payload = agent._resolve_items(
                user_message="neutral request",
                routed_intent="CATALOG_SEARCH",
                catalog_category="fashion",
                wants_personal_recommendation=False,
                style_label="style",
                item_type="outer",
            )

        self.assertIsNotNone(payload)
        assert payload is not None
        self.assertEqual(
            [item.get("source_url") for item in payload.get("items", [])[:3]],
            [
                "https://www.musinsa.com/products/2",
                "https://www.musinsa.com/products/1",
                "https://www.musinsa.com/products/3",
            ],
        )
