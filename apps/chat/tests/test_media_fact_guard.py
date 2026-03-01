from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.services import ChatService


class MediaFactGuardTests(SimpleTestCase):
    def test_is_media_fact_query_detects_plot_question(self):
        self.assertTrue(ChatService._is_media_fact_query("나 혼자만 레벨업 무슨 내용이야?"))
        self.assertTrue(ChatService._is_media_fact_query("원작이 뭐야?"))
        self.assertFalse(ChatService._is_media_fact_query("오늘 퀘스트 뭐야?"))

    def test_build_unverified_media_reply_has_no_hard_claim(self):
        reply = ChatService._build_unverified_media_reply(user_message="나 혼자만 레벨업 무슨 내용이야?")
        self.assertIn("검증되지 않아 단정하지 않겠습니다", reply)
        self.assertIn("나 혼자만 레벨업", reply)

