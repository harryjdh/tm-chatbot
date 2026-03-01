from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.tool_planner import ToolPlanner


class ToolPlannerTests(SimpleTestCase):
    def test_profile_and_catalog_for_personality_fashion_request(self):
        planner = ToolPlanner()
        plan = planner.plan(
            user_message="내 성향에 맞는 옷 추천해줘",
            routed_intent="OFF_TOPIC",
            policy_tool="none",
        )

        self.assertEqual(plan.override_intent, "CATALOG_SEARCH")
        self.assertEqual(plan.tool_names, ("profile", "catalog"))

    def test_catalog_only_for_plain_catalog_request(self):
        planner = ToolPlanner()
        plan = planner.plan(
            user_message="무신사 옷 추천해줘",
            routed_intent="CATALOG_SEARCH",
            policy_tool="catalog",
        )

        self.assertEqual(plan.override_intent, "CATALOG_SEARCH")
        self.assertEqual(plan.tool_names, ("catalog",))

    def test_profile_for_personal_activity_recommendation(self):
        planner = ToolPlanner()
        plan = planner.plan(
            user_message="내 성향 기반 활동 추천해줘",
            routed_intent="OFF_TOPIC",
            policy_tool="none",
        )

        self.assertEqual(plan.override_intent, "ACTIVITY_RECOMMENDATION")
        self.assertEqual(plan.tool_names, ("profile",))

