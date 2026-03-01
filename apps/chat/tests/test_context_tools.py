from __future__ import annotations

from unittest.mock import patch

from django.test import SimpleTestCase

from apps.chat.tools.context import (
    MusicRecommendationService,
    PlaceSearchService,
    WeatherRecommendationService,
    music_recommendation_tool,
    place_search_tool,
    weather_tool,
)


class WeatherRecommendationServiceTests(SimpleTestCase):
    def test_recommend_with_open_meteo_payload(self):
        service = WeatherRecommendationService()
        geo_payload = {"results": [{"name": "Seoul", "latitude": 37.56, "longitude": 126.97}]}
        weather_payload = {"current": {"temperature_2m": 18.4, "weather_code": 0}}
        with patch.object(service, "_http_get_json", side_effect=[geo_payload, weather_payload]):
            result = service.recommend(location="서울")

        self.assertEqual(result.get("location"), "Seoul")
        self.assertEqual(result.get("summary"), "맑음")
        self.assertTrue(isinstance(result.get("activity_suggestions"), list))

    def test_recommend_fallback_on_empty_geocode(self):
        service = WeatherRecommendationService()
        with patch.object(service, "_http_get_json", return_value={}):
            result = service.recommend(location="unknown")
        self.assertIn("실시간 확인하지 못했습니다", str(result.get("summary", "")))


class PlaceSearchServiceTests(SimpleTestCase):
    def test_search_returns_structured_items(self):
        service = PlaceSearchService()
        payload = [
            {
                "name": "서울숲",
                "display_name": "서울특별시 성동구 서울숲길 273",
                "osm_type": "way",
                "osm_id": "12345",
            }
        ]
        with patch.object(service, "_http_get_json", return_value=payload):
            result = service.search(query="러닝코스", location="서울", limit=3)

        self.assertEqual(result.get("query"), "러닝코스")
        items = result.get("items", [])
        self.assertEqual(len(items), 1)
        self.assertIn("openstreetmap.org", items[0].get("url", ""))


class MusicRecommendationServiceTests(SimpleTestCase):
    def test_recommend_returns_tracks(self):
        service = MusicRecommendationService()
        result = service.recommend(
            user_message="집중할 때 들을 음악 추천해줘",
            mood="calm",
            focus_level="high",
            activity="study",
            limit=3,
        )
        tracks = result.get("tracks", [])
        self.assertEqual(len(tracks), 3)
        self.assertTrue(all("search_url" in track for track in tracks))


class ContextToolWrappersTests(SimpleTestCase):
    def test_weather_tool_wrapper(self):
        with patch("apps.chat.tools.context.WeatherRecommendationService.recommend", return_value={"summary": "맑음"}):
            result = weather_tool.invoke({"location": "서울"})
        self.assertEqual(result.get("summary"), "맑음")

    def test_place_tool_wrapper(self):
        expected = {"query": "러닝코스", "location": "서울", "items": []}
        with patch("apps.chat.tools.context.PlaceSearchService.search", return_value=expected):
            result = place_search_tool.invoke({"query": "러닝코스", "location": "서울", "limit": 3})
        self.assertEqual(result, expected)

    def test_music_tool_wrapper(self):
        expected = {"tracks": [{"title": "x"}]}
        with patch("apps.chat.tools.context.MusicRecommendationService.recommend", return_value=expected):
            result = music_recommendation_tool.invoke({"user_message": "집중할 때 음악 추천"})
        self.assertEqual(result, expected)
