from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.intent_policy import get_intent_policy, policy_prefers_tools, policy_uses_rag


class IntentPolicyEvidenceModeTests(SimpleTestCase):
    def test_catalog_search_is_tool_only(self):
        policy = get_intent_policy("CATALOG_SEARCH")
        self.assertEqual(policy.evidence_mode, "TOOL_ONLY")
        self.assertTrue(policy_prefers_tools(policy))
        self.assertFalse(policy_uses_rag(policy))

    def test_app_general_is_rag_then_tool(self):
        policy = get_intent_policy("APP_GENERAL")
        self.assertEqual(policy.evidence_mode, "RAG_THEN_TOOL")
        self.assertTrue(policy_prefers_tools(policy))
        self.assertTrue(policy_uses_rag(policy))

    def test_ask_help_is_rag_only(self):
        policy = get_intent_policy("ASK_HELP")
        self.assertEqual(policy.evidence_mode, "RAG_ONLY")
        self.assertFalse(policy_prefers_tools(policy))
        self.assertTrue(policy_uses_rag(policy))
