from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.intent_gate import gate_intent


class IntentGateTests(SimpleTestCase):
    def test_gate_routes_fashion_to_catalog_search(self):
        result = gate_intent(
            user_message="무신사에서 애슬레저 옷 추천해줘",
            routed_intent="APP_GENERAL",
            catalog_category="fashion",
            wants_personal_recommendation=True,
        )
        self.assertEqual(result.get("intent"), "CATALOG_SEARCH")
        self.assertEqual(result.get("category"), "fashion")

    def test_gate_routes_activity_to_activity_recommendation(self):
        result = gate_intent(
            user_message="내 성향 기반 활동 추천해줘",
            routed_intent="OFF_TOPIC",
            catalog_category="",
            wants_personal_recommendation=True,
        )
        self.assertEqual(result.get("intent"), "ACTIVITY_RECOMMENDATION")
