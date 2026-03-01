from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.tools.action import (
    ACTION_BOOK_PURCHASE,
    ACTION_GAME_INSTALL,
    ACTION_MUSIC_PLAY,
    ACTION_MOVIE_BOOKING,
    build_action_items,
    detect_action_category,
)
from apps.chat.intent_policy import get_intent_policy
from apps.chat.services import ChatService


class _StubLangChainRuntime:
    available = True
    reason = "ok"

    def invoke_with_tools(self, **kwargs):
        _ = kwargs
        return None, [
            {
                "name": "detect_action_category_tool",
                "args": {"message": "인터스텔라 예매해줘"},
                "output": ACTION_MOVIE_BOOKING,
                "call_id": "call_1",
            },
            {
                "name": "build_action_items_tool",
                "args": {"category": ACTION_MOVIE_BOOKING, "user_message": "인터스텔라 예매해줘"},
                "output": [
                    {
                        "category": ACTION_MOVIE_BOOKING,
                        "type": "open_url",
                        "label": "CGV 예매",
                        "url": "https://m.cgv.co.kr/WebAPP/Ticketing/",
                    }
                ],
                "call_id": "call_2",
            },
        ]


class ActionToolTests(SimpleTestCase):
    def test_detect_action_category(self):
        self.assertEqual(detect_action_category("인터스텔라 영화 예매해줘"), ACTION_MOVIE_BOOKING)
        self.assertEqual(detect_action_category("인터스텔라 예매해줘"), ACTION_MOVIE_BOOKING)
        self.assertEqual(detect_action_category("인터스텔라 볼래"), ACTION_MOVIE_BOOKING)
        self.assertEqual(detect_action_category("영화 재생해줘"), ACTION_MOVIE_BOOKING)
        self.assertEqual(detect_action_category("자기계발 책 구매하고 싶어"), ACTION_BOOK_PURCHASE)
        self.assertEqual(detect_action_category("하데스 게임 설치하고 싶어"), ACTION_GAME_INSTALL)
        self.assertEqual(detect_action_category("세이노의 가르침 구매하고 싶어"), ACTION_BOOK_PURCHASE)
        self.assertEqual(detect_action_category("Civilization VI 설치해줘"), ACTION_GAME_INSTALL)
        self.assertIsNone(detect_action_category("운동할 때 들을 노래 추천해줘"))
        self.assertEqual(detect_action_category("아이유 노래 틀어줘"), ACTION_MUSIC_PLAY)
        self.assertEqual(detect_action_category("에스파 위플래쉬 재생해줘"), ACTION_MUSIC_PLAY)

    def test_build_book_purchase_actions(self):
        actions = build_action_items(
            category=ACTION_BOOK_PURCHASE,
            user_message="자기계발 책 구매하고 싶어",
            catalog_items=[{"title": "아주 작은 습관의 힘"}],
        )
        self.assertGreaterEqual(len(actions), 2)
        self.assertTrue(all(item.get("category") == ACTION_BOOK_PURCHASE for item in actions))
        self.assertTrue(any("교보문고" in item.get("label", "") for item in actions))

    def test_build_game_install_actions_with_steam_item(self):
        actions = build_action_items(
            category=ACTION_GAME_INSTALL,
            user_message="하데스 설치",
            catalog_items=[{"source_url": "https://store.steampowered.com/app/1145360/Hades/"}],
        )
        self.assertGreaterEqual(len(actions), 1)
        self.assertEqual(actions[0].get("category"), ACTION_GAME_INSTALL)
        self.assertTrue(any("steam://install/" in item.get("url", "") for item in actions))

    def test_build_action_reply_renders_links(self):
        actions = build_action_items(
            category=ACTION_MOVIE_BOOKING,
            user_message="인터스텔라 영화 예매해줘",
            catalog_items=[],
        )
        reply = ChatService._build_action_reply(action_category=ACTION_MOVIE_BOOKING, actions=actions)
        self.assertIn("영화 상영관/OTT", reply)
        self.assertIn("http", reply)
        self.assertIn("OTT", reply)

    def test_build_action_reply_for_music(self):
        actions = build_action_items(
            category=ACTION_MUSIC_PLAY,
            user_message="노래 틀어줘",
            catalog_items=[],
        )
        reply = ChatService._build_action_reply(action_category=ACTION_MUSIC_PLAY, actions=actions)
        self.assertIn("음악 재생/검색", reply)
        self.assertIn("http", reply)

    def test_build_game_install_actions_contains_playstore_link(self):
        actions = build_action_items(
            category=ACTION_GAME_INSTALL,
            user_message="Civilization VI 설치해줘",
            catalog_items=[],
        )
        self.assertTrue(any("play.google.com/store/search" in item.get("url", "") for item in actions))

    def test_movie_actions_include_ott_links(self):
        actions = build_action_items(
            category=ACTION_MOVIE_BOOKING,
            user_message="인터스텔라 영화 예매해줘",
            catalog_items=[],
        )
        urls = [str(item.get("url", "")) for item in actions]
        self.assertTrue(any("netflix.com/search" in url for url in urls))
        self.assertTrue(any("watcha.com/search" in url for url in urls))

    def test_build_music_actions_contains_streaming_links(self):
        actions = build_action_items(
            category=ACTION_MUSIC_PLAY,
            user_message="집중할 때 들을 음악 틀어줘",
            catalog_items=[],
        )
        self.assertGreaterEqual(len(actions), 3)
        self.assertTrue(all(item.get("category") == ACTION_MUSIC_PLAY for item in actions))
        urls = [str(item.get("url", "")) for item in actions]
        self.assertTrue(any("music.youtube.com/search" in url for url in urls))
        self.assertTrue(any("open.spotify.com/search" in url for url in urls))

    def test_should_attempt_action_tool_calling(self):
        self.assertTrue(ChatService._should_attempt_action_tool_calling("인터스텔라 예매해줘"))
        self.assertTrue(ChatService._should_attempt_action_tool_calling("세이노의 가르침 구매하고 싶어"))
        self.assertTrue(ChatService._should_attempt_action_tool_calling("오늘의 퀘스트 알려줘"))
        self.assertFalse(ChatService._should_attempt_action_tool_calling("   "))

    def test_is_quest_help_request(self):
        self.assertTrue(ChatService._is_quest_help_request("퀘스트 다음 단계 어떻게 해?"))
        self.assertFalse(ChatService._is_quest_help_request("영화 추천해줘"))

    def test_personal_activity_recommendation_detection_with_alternative_request(self):
        self.assertTrue(ChatService._is_personal_activity_recommendation_question("러닝 말고 다른 운동 추천해줘"))

    def test_should_attempt_web_search_for_fashion_query(self):
        service = object.__new__(ChatService)
        service.web_search_service = type("S", (), {"enabled": True})()
        should = service._should_attempt_web_search(
            user_message="나한테 어울리는 가을 코디 브랜드 추천해줘",
            route_intent="APP_GENERAL",
            action_category=None,
            policy=get_intent_policy("APP_GENERAL"),
        )
        self.assertTrue(should)

    def test_should_attempt_web_search_for_simple_fashion_question(self):
        service = object.__new__(ChatService)
        service.web_search_service = type("S", (), {"enabled": True})()
        should = service._should_attempt_web_search(
            user_message="옷 뭐있어?",
            route_intent="APP_GENERAL",
            action_category=None,
            policy=get_intent_policy("APP_GENERAL"),
        )
        self.assertTrue(should)

    def test_should_not_attempt_web_search_when_action_category_exists(self):
        service = object.__new__(ChatService)
        service.web_search_service = type("S", (), {"enabled": True})()
        should = service._should_attempt_web_search(
            user_message="인터스텔라 예매해줘",
            route_intent="APP_GENERAL",
            action_category="movie_booking",
            policy=get_intent_policy("APP_GENERAL"),
        )
        self.assertFalse(should)

    def test_select_web_search_items_for_response_ranks_fashion_domains(self):
        items = [
            {
                "title": "일반 블로그 코디 모음",
                "url": "https://example.com/blog",
                "snippet": "가을 코디 참고",
                "source": "example.com",
            },
            {
                "title": "무신사 코디 추천",
                "url": "https://www.musinsa.com/app/",
                "snippet": "남자 가을 코디 아이템",
                "source": "www.musinsa.com",
            },
            {
                "title": "29CM 아우터 추천",
                "url": "https://www.29cm.co.kr/",
                "snippet": "가을 아우터 큐레이션",
                "source": "www.29cm.co.kr",
            },
        ]
        selected = ChatService._select_web_search_items_for_response(
            user_message="가을 코디 추천해줘",
            items=items,
            category="fashion",
            max_items=2,
        )
        self.assertEqual(len(selected), 2)
        self.assertTrue(any("musinsa" in item["source"] for item in selected))

    def test_normalize_action_items_payload(self):
        payload = [
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": "CGV 예매",
                "url": "https://m.cgv.co.kr/WebAPP/Ticketing/",
            },
            {"category": "", "type": "open_url", "label": "bad", "url": "https://example.com"},
        ]
        normalized = ChatService._normalize_action_items_payload(payload)
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0]["category"], ACTION_MOVIE_BOOKING)

    def test_resolve_actions_via_tool_calling(self):
        service = object.__new__(ChatService)
        service.langchain_runtime = _StubLangChainRuntime()
        service.langchain_action_tools = [object()]

        category, actions, debug = service._resolve_actions_via_tool_calling(user_message="인터스텔라 예매해줘")

        self.assertEqual(category, ACTION_MOVIE_BOOKING)
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["category"], ACTION_MOVIE_BOOKING)
        self.assertTrue(bool(debug.get("used")))

