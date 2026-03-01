from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

from django.conf import settings

try:
    from langchain_core.tools import tool

    _LANGCHAIN_TOOL_AVAILABLE = True
except Exception:  # pragma: no cover - optional runtime dependency
    _LANGCHAIN_TOOL_AVAILABLE = False

    def tool(*_args, **_kwargs):  # type: ignore[no-redef]
        def _decorator(func):
            return func

        return _decorator


logger = logging.getLogger(__name__)


class _BaseHTTPService:
    def __init__(self) -> None:
        self.timeout_sec = float(getattr(settings, "CHAT_CONTEXT_TOOL_TIMEOUT_SEC", 4.0))

    def _http_get_json(self, *, url: str) -> object:
        request_obj = Request(
            url=url,
            method="GET",
            headers={
                "Accept": "application/json",
                "User-Agent": "tamacoach-chatbot/1.0",
            },
        )
        try:
            with urlopen(request_obj, timeout=self.timeout_sec) as response:
                payload = response.read().decode("utf-8", errors="ignore")
        except Exception as exc:
            logger.warning("Context tool request failed: %s", exc)
            return {}
        if not payload:
            return {}
        try:
            return json.loads(payload)
        except json.JSONDecodeError:
            return {}


class WeatherRecommendationService(_BaseHTTPService):
    GEO_URL = "https://geocoding-api.open-meteo.com/v1/search"
    WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

    def recommend(self, *, location: str = "서울") -> dict[str, Any]:
        normalized_location = str(location or "서울").strip() or "서울"
        geo = self._http_get_json(
            url=(
                f"{self.GEO_URL}?name={quote_plus(normalized_location)}&count=1"
                "&language=ko&format=json"
            )
        )
        if not isinstance(geo, dict):
            return self._fallback(location=normalized_location)
        rows = geo.get("results", [])
        if not isinstance(rows, list) or not rows:
            return self._fallback(location=normalized_location)

        first = rows[0] if isinstance(rows[0], dict) else {}
        lat = first.get("latitude")
        lon = first.get("longitude")
        resolved_name = str(first.get("name") or normalized_location).strip() or normalized_location
        if lat is None or lon is None:
            return self._fallback(location=resolved_name)

        weather = self._http_get_json(
            url=(
                f"{self.WEATHER_URL}?latitude={lat}&longitude={lon}"
                "&current=temperature_2m,weather_code&timezone=auto"
            )
        )
        if not isinstance(weather, dict):
            return self._fallback(location=resolved_name)
        current = weather.get("current", {})
        if not isinstance(current, dict):
            return self._fallback(location=resolved_name)

        temp = current.get("temperature_2m")
        code = int(current.get("weather_code", 0) or 0)
        summary = self._code_to_summary(code)
        suggestions = self._suggestions(summary=summary, temp=temp)
        return {
            "location": resolved_name,
            "temperature_c": temp,
            "weather_code": code,
            "summary": summary,
            "activity_suggestions": suggestions,
        }

    @staticmethod
    def _code_to_summary(code: int) -> str:
        if code in {0}:
            return "맑음"
        if code in {1, 2, 3}:
            return "구름 많음"
        if code in {45, 48}:
            return "안개"
        if code in {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}:
            return "비"
        if code in {71, 73, 75, 77, 85, 86}:
            return "눈"
        if code in {95, 96, 99}:
            return "뇌우"
        return "기상 상태 보통"

    @staticmethod
    def _suggestions(*, summary: str, temp: Any) -> list[str]:
        items: list[str] = []
        try:
            t = float(temp)
        except Exception:
            t = 20.0

        if "비" in summary or "눈" in summary or "뇌우" in summary:
            items.append("실내 러닝머신/홈트 루틴으로 대체하세요.")
            items.append("서점·도서관에서 30분 집중 독서로 전환하세요.")
        else:
            if 5 <= t <= 24:
                items.append("야외 러닝 20~40분 진행하기 좋습니다.")
                items.append("가벼운 산책+정리 루틴을 붙이면 효과적입니다.")
            elif t < 5:
                items.append("체온 유지 중심으로 실내 유산소를 권장합니다.")
            else:
                items.append("무더위 시간대는 피하고 실내 운동을 권장합니다.")

        return items[:3]

    @staticmethod
    def _fallback(*, location: str) -> dict[str, Any]:
        return {
            "location": location,
            "temperature_c": None,
            "weather_code": None,
            "summary": "날씨 정보를 실시간 확인하지 못했습니다.",
            "activity_suggestions": [
                "실내 20분 루틴(스트레칭+코어)으로 시작하세요.",
                "근처 서점/도서관에서 짧은 독서 루틴을 붙여보세요.",
            ],
        }


class PlaceSearchService(_BaseHTTPService):
    SEARCH_URL = "https://nominatim.openstreetmap.org/search"

    def search(self, *, query: str, location: str = "서울", limit: int = 5) -> dict[str, Any]:
        normalized_query = re.sub(r"\s+", " ", str(query or "").strip())
        normalized_location = re.sub(r"\s+", " ", str(location or "서울").strip()) or "서울"
        if not normalized_query:
            return {"query": "", "location": normalized_location, "items": []}

        safe_limit = max(1, min(int(limit or 5), 8))
        full_query = f"{normalized_location} {normalized_query}"
        payload = self._http_get_json(
            url=(
                f"{self.SEARCH_URL}?q={quote_plus(full_query)}&format=jsonv2"
                f"&limit={safe_limit}&addressdetails=1&accept-language=ko"
            )
        )
        if not isinstance(payload, list):
            return {"query": normalized_query, "location": normalized_location, "items": []}

        items: list[dict[str, str]] = []
        for row in payload[:safe_limit]:
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or row.get("display_name") or "").strip()
            display_name = str(row.get("display_name") or "").strip()
            osm_type = str(row.get("osm_type") or "").strip()
            osm_id = str(row.get("osm_id") or "").strip()
            if not display_name:
                continue

            openstreetmap_url = ""
            if osm_type and osm_id:
                mapped_type = {"node": "N", "way": "W", "relation": "R"}.get(osm_type.lower(), "")
                if mapped_type:
                    openstreetmap_url = f"https://www.openstreetmap.org/{mapped_type}{osm_id}"
            if not openstreetmap_url:
                lat = str(row.get("lat") or "").strip()
                lon = str(row.get("lon") or "").strip()
                if lat and lon:
                    openstreetmap_url = f"https://www.openstreetmap.org/?mlat={lat}&mlon={lon}#map=16/{lat}/{lon}"

            items.append(
                {
                    "name": name or display_name,
                    "address": display_name,
                    "url": openstreetmap_url,
                }
            )

        return {
            "query": normalized_query,
            "location": normalized_location,
            "items": items,
        }


class MusicRecommendationService:
    _POOL: list[dict[str, str]] = [
        {"title": "Weightless", "artist": "Marconi Union", "tags": "calm focus relax"},
        {"title": "Lofi Study Beats", "artist": "Various", "tags": "focus study coding"},
        {"title": "Blinding Lights", "artist": "The Weeknd", "tags": "energy run workout"},
        {"title": "Ditto", "artist": "NewJeans", "tags": "light mood walk"},
        {"title": "Attention", "artist": "NewJeans", "tags": "light focus"},
        {"title": "Whiplash", "artist": "aespa", "tags": "energy gym run"},
        {"title": "Hype Boy", "artist": "NewJeans", "tags": "energy mood"},
        {"title": "Night Dancer", "artist": "imase", "tags": "night walk mood"},
        {"title": "Time", "artist": "Hans Zimmer", "tags": "focus deep"},
        {"title": "Experience", "artist": "Ludovico Einaudi", "tags": "focus calm deep"},
    ]

    def recommend(
        self,
        *,
        user_message: str,
        mood: str = "",
        focus_level: str = "",
        activity: str = "",
        limit: int = 5,
    ) -> dict[str, Any]:
        text = " ".join(
            [
                str(user_message or "").lower(),
                str(mood or "").lower(),
                str(focus_level or "").lower(),
                str(activity or "").lower(),
            ]
        )
        safe_limit = max(1, min(int(limit or 5), 8))
        scored: list[tuple[int, dict[str, str]]] = []
        for track in self._POOL:
            tags = track.get("tags", "")
            score = self._score(text=text, tags=tags)
            scored.append((score, track))
        scored.sort(key=lambda row: row[0], reverse=True)

        selected: list[dict[str, str]] = []
        for _, track in scored[:safe_limit]:
            q = quote_plus(f"{track['artist']} {track['title']}")
            selected.append(
                {
                    "title": track["title"],
                    "artist": track["artist"],
                    "reason": self._reason(text=text),
                    "search_url": f"https://open.spotify.com/search/{q}",
                }
            )

        return {
            "mood": mood,
            "focus_level": focus_level,
            "activity": activity,
            "tracks": selected,
        }

    @staticmethod
    def _score(*, text: str, tags: str) -> int:
        base = 1
        for token in tags.split():
            if token in text:
                base += 3
        return base

    @staticmethod
    def _reason(*, text: str) -> str:
        if any(token in text for token in ("집중", "focus", "공부", "코딩", "독서")):
            return "집중 유지에 도움이 되는 템포/분위기"
        if any(token in text for token in ("운동", "run", "러닝", "헬스", "workout")):
            return "운동 리듬 유지에 유리한 에너지"
        if any(token in text for token in ("휴식", "calm", "차분", "relax")):
            return "긴장 완화에 맞는 차분한 분위기"
        return "요청한 분위기에 맞는 후보"


@tool("weather_tool")
def weather_tool(location: str = "서울") -> dict[str, Any]:
    """Get current weather and activity suggestions for a location."""
    return WeatherRecommendationService().recommend(location=location)


@tool("place_search_tool")
def place_search_tool(query: str, location: str = "서울", limit: int = 5) -> dict[str, Any]:
    """Search nearby places such as running courses, gyms, and bookstores."""
    return PlaceSearchService().search(query=query, location=location, limit=limit)


@tool("music_recommendation_tool")
def music_recommendation_tool(
    user_message: str,
    mood: str = "",
    focus_level: str = "",
    activity: str = "",
    limit: int = 5,
) -> dict[str, Any]:
    """Recommend track candidates by mood/focus/activity and return playable search links."""
    return MusicRecommendationService().recommend(
        user_message=user_message,
        mood=mood,
        focus_level=focus_level,
        activity=activity,
        limit=limit,
    )


def build_langchain_context_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [weather_tool, place_search_tool, music_recommendation_tool]


__all__ = [
    "WeatherRecommendationService",
    "PlaceSearchService",
    "MusicRecommendationService",
    "weather_tool",
    "place_search_tool",
    "music_recommendation_tool",
    "build_langchain_context_tools",
]
