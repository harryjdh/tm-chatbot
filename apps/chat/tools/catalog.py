from __future__ import annotations

import json
import logging
import re
from typing import Any
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen

try:
    from langchain_core.tools import tool

    _LANGCHAIN_TOOL_AVAILABLE = True
except Exception:  # pragma: no cover - optional runtime dependency
    _LANGCHAIN_TOOL_AVAILABLE = False

    def tool(*_args, **_kwargs):  # type: ignore[no-redef]
        def _decorator(func):
            return func

        return _decorator

from django.conf import settings

logger = logging.getLogger(__name__)

BOOK_CATEGORY = "book"
GAME_CATEGORY = "game"
FASHION_CATEGORY = "fashion"
MUSIC_CATEGORY = "music"

FALLBACK_BOOKS: dict[str, list[dict[str, str]]] = {
    "selfdev": [
        {
            "title": "아주 작은 습관의 힘",
            "subtitle": "James Clear",
            "summary": "습관 설계와 자기계발 루틴을 만들 때 도움이 되는 실전형 책입니다.",
        },
        {
            "title": "세이노의 가르침",
            "subtitle": "세이노",
            "summary": "성장과 실행 중심의 현실적인 조언을 담은 자기계발서입니다.",
        },
    ],
    "psychology": [
        {
            "title": "미움받을 용기",
            "subtitle": "기시미 이치로",
            "summary": "관계와 자기 인식에 대한 심리학 입문서로 추천됩니다.",
        },
    ],
    "development": [
        {
            "title": "클린 코드",
            "subtitle": "Robert C. Martin",
            "summary": "개발 실무에서 읽기 좋은 코드 원칙을 정리한 책입니다.",
        },
    ],
    "default": [
        {
            "title": "원씽",
            "subtitle": "Gary Keller",
            "summary": "집중과 우선순위 관리에 초점을 둔 자기계발서입니다.",
        },
    ],
}

FALLBACK_GAMES: dict[str, list[dict[str, str]]] = {
    "healing": [
        {
            "title": "Stardew Valley",
            "subtitle": "힐링/생활형",
            "summary": "차분한 루틴 플레이에 잘 맞는 힐링 게임입니다.",
        },
    ],
    "strategy": [
        {
            "title": "Slay the Spire",
            "subtitle": "전략/로그라이크",
            "summary": "턴 기반 전략 플레이를 즐기기 좋은 게임입니다.",
        },
    ],
    "default": [
        {
            "title": "Hades",
            "subtitle": "액션/로그라이크",
            "summary": "몰입감 있는 액션 루프를 즐길 수 있는 게임입니다.",
        },
    ],
}


def infer_catalog_category(message: str) -> str | None:
    lowered = (message or "").lower()

    fashion_keywords = (
        "옷",
        "패션",
        "코디",
        "스타일",
        "브랜드",
        "무신사",
        "상의",
        "하의",
        "아우터",
        "신발",
        "fashion",
        "clothes",
        "outfit",
    )
    book_keywords = ("책", "도서", "전자책", "ebook", "book", "소설")
    game_keywords = ("게임", "스팀", "콘솔", "playstation", "xbox", "닌텐도", "game")
    music_keywords = (
        "노래",
        "음악",
        "뮤직",
        "곡",
        "앨범",
        "아티스트",
        "플레이리스트",
        "music",
        "song",
        "track",
        "playlist",
        "spotify",
        "melon",
        "apple music",
        "youtube music",
    )

    if any(token in lowered for token in fashion_keywords):
        return FASHION_CATEGORY
    if any(token in lowered for token in music_keywords):
        return MUSIC_CATEGORY
    if any(token in lowered for token in game_keywords):
        return GAME_CATEGORY
    if any(token in lowered for token in book_keywords):
        return BOOK_CATEGORY
    return None


def is_catalog_search_request(message: str) -> bool:
    lowered = (message or "").lower()
    intent_keywords = (
        "추천",
        "추천해줘",
        "추천해 줘",
        "찾아줘",
        "골라줘",
        "뭐",
        "무슨",
        "어때",
        "어떤가",
        "괜찮",
        "읽을까",
        "구매",
        "재생",
        "틀어줘",
        "들려줘",
        "play",
        "listen",
    )
    return any(token in lowered for token in intent_keywords)


class CatalogSearchService:
    def __init__(self) -> None:
        self.enabled = bool(getattr(settings, "CATALOG_SEARCH_ENABLED", True))
        try:
            self.timeout_sec = float(getattr(settings, "CATALOG_SEARCH_TIMEOUT_SEC", 3.0))
        except (TypeError, ValueError):
            self.timeout_sec = 3.0

        self.book_provider = str(getattr(settings, "CATALOG_BOOK_PROVIDER", "google_books")).strip().lower()
        self.game_provider = str(getattr(settings, "CATALOG_GAME_PROVIDER", "steam")).strip().lower()
        self.music_provider = str(getattr(settings, "CATALOG_MUSIC_PROVIDER", "itunes")).strip().lower()
        self.google_books_api_url = str(
            getattr(settings, "CATALOG_GOOGLE_BOOKS_API_URL", "https://www.googleapis.com/books/v1/volumes")
        ).strip()
        self.steam_search_api_url = str(
            getattr(settings, "CATALOG_STEAM_SEARCH_API_URL", "https://store.steampowered.com/api/storesearch")
        ).strip()
        self.itunes_search_api_url = str(
            getattr(settings, "CATALOG_ITUNES_SEARCH_API_URL", "https://itunes.apple.com/search")
        ).strip()

    def search(self, *, category: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
        if not self.enabled:
            return []

        normalized_category = str(category or "").strip().lower()
        normalized_query = self._normalize_query(query)
        if not normalized_category or not normalized_query:
            return []

        safe_limit = max(1, min(int(limit), 10))

        if normalized_category == BOOK_CATEGORY:
            results = self._search_books(query=normalized_query, limit=safe_limit)
            return results or self._fallback_catalog(category=BOOK_CATEGORY, query=normalized_query, limit=safe_limit)

        if normalized_category == GAME_CATEGORY:
            results = self._search_games(query=normalized_query, limit=safe_limit)
            return results or self._fallback_catalog(category=GAME_CATEGORY, query=normalized_query, limit=safe_limit)

        if normalized_category == FASHION_CATEGORY:
            return self._search_fashion(query=normalized_query, limit=safe_limit)
        if normalized_category == MUSIC_CATEGORY:
            results = self._search_music(query=normalized_query, limit=safe_limit)
            return results or self._fallback_music_catalog(query=normalized_query, limit=safe_limit)

        return []

    def _search_books(self, *, query: str, limit: int) -> list[dict[str, Any]]:
        if self.book_provider != "google_books" or not self.google_books_api_url:
            return []

        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query_variant in self._build_book_queries(query):
            payload = self._http_get_json(
                base_url=self.google_books_api_url,
                query_params={
                    "q": query_variant,
                    "maxResults": limit,
                    "langRestrict": "ko",
                    "printType": "books",
                },
            )
            items = payload.get("items", [])
            if not isinstance(items, list):
                continue

            for raw in items:
                if not isinstance(raw, dict):
                    continue
                volume_info = raw.get("volumeInfo")
                if not isinstance(volume_info, dict):
                    continue

                title = str(volume_info.get("title") or "").strip()
                if not title:
                    continue
                key = title.lower()
                if key in seen:
                    continue
                seen.add(key)

                authors_raw = volume_info.get("authors")
                authors = [str(item).strip() for item in authors_raw] if isinstance(authors_raw, list) else []
                subtitle = ", ".join([a for a in authors if a])
                description = re.sub(r"\s+", " ", str(volume_info.get("description") or "").strip())
                if len(description) > 160:
                    description = f"{description[:157]}..."
                info_link = str(volume_info.get("infoLink") or "").strip()

                results.append(
                    {
                        "category": BOOK_CATEGORY,
                        "title": title,
                        "subtitle": subtitle,
                        "summary": description,
                        "source_url": info_link,
                        "provider": "google_books",
                    }
                )
                if len(results) >= limit:
                    return results

        return results

    def _search_games(self, *, query: str, limit: int) -> list[dict[str, Any]]:
        if self.game_provider != "steam" or not self.steam_search_api_url:
            return []

        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query_variant in self._build_game_queries(query):
            payload = self._http_get_json(
                base_url=self.steam_search_api_url,
                query_params={"term": query_variant, "l": "koreana", "cc": "kr"},
            )
            items = payload.get("items", [])
            if not isinstance(items, list):
                continue

            for raw in items:
                if not isinstance(raw, dict):
                    continue
                app_id = raw.get("id")
                title = str(raw.get("name") or "").strip()
                if not title:
                    continue
                key = title.lower()
                if key in seen:
                    continue
                seen.add(key)

                source_url = ""
                try:
                    source_url = f"https://store.steampowered.com/app/{int(app_id)}"
                except (TypeError, ValueError):
                    source_url = ""

                price_text = self._extract_steam_price_text(raw.get("price"))
                summary = "Steam 검색 결과"
                if price_text:
                    summary = f"Steam 검색 결과, 가격 {price_text}"

                results.append(
                    {
                        "category": GAME_CATEGORY,
                        "title": title,
                        "subtitle": price_text,
                        "summary": summary,
                        "source_url": source_url,
                        "provider": "steam",
                    }
                )
                if len(results) >= limit:
                    return results

        return results

    def _search_fashion(self, *, query: str, limit: int) -> list[dict[str, Any]]:
        raw_query = str(query or "")
        lowered_raw = raw_query.lower()
        prefer_musinsa = any(token in lowered_raw for token in ("무신사", "musinsa"))

        base_query = self._normalize_fashion_query(raw_query)
        style_terms = self._derive_fashion_style_terms(base_query)
        safe_limit = max(1, min(int(limit), 5))

        items: list[dict[str, Any]] = []
        for idx, term in enumerate(style_terms[:safe_limit], start=1):
            scoped_query = self._compose_fashion_search_phrase(base_query=base_query, term=term)
            encoded = quote_plus(scoped_query)

            if prefer_musinsa:
                provider = "musinsa"
                source_url = f"https://www.musinsa.com/search/musinsa/integration?q={encoded}"
                subtitle = "무신사"
            elif idx % 3 == 1:
                provider = "musinsa"
                source_url = f"https://www.musinsa.com/search/musinsa/integration?q={encoded}"
                subtitle = "무신사"
            elif idx % 3 == 2:
                provider = "29cm"
                source_url = f"https://www.29cm.co.kr/search?keyword={encoded}"
                subtitle = "29CM"
            else:
                provider = "naver_shopping"
                source_url = f"https://search.shopping.naver.com/search/all?query={encoded}"
                subtitle = "Naver Shopping"

            items.append(
                {
                    "category": FASHION_CATEGORY,
                    "title": f"{term} 상품 후보",
                    "subtitle": subtitle,
                    "summary": f"{base_query} 스타일에 맞는 {term} 중심으로 후보를 추렸어요.",
                    "source_url": source_url,
                    "provider": provider,
                }
            )

        return items[:safe_limit]

    def _search_music(self, *, query: str, limit: int) -> list[dict[str, Any]]:
        if self.music_provider != "itunes" or not self.itunes_search_api_url:
            return []

        results: list[dict[str, Any]] = []
        seen: set[str] = set()
        for query_variant in self._build_music_queries(query):
            payload = self._http_get_json(
                base_url=self.itunes_search_api_url,
                query_params={
                    "term": query_variant,
                    "entity": "song",
                    "media": "music",
                    "country": "KR",
                    "limit": limit,
                },
            )
            items = payload.get("results", [])
            if not isinstance(items, list):
                continue

            for raw in items:
                if not isinstance(raw, dict):
                    continue
                title = str(raw.get("trackName") or "").strip()
                if not title:
                    continue
                artist = str(raw.get("artistName") or "").strip()
                key = f"{title.lower()}::{artist.lower()}"
                if key in seen:
                    continue
                seen.add(key)

                album = str(raw.get("collectionName") or "").strip()
                search_query = f"{title} {artist}".strip()
                source_url = f"https://music.youtube.com/search?q={quote_plus(search_query)}"
                summary = f"앨범: {album}" if album else "음원 검색 결과"
                results.append(
                    {
                        "category": MUSIC_CATEGORY,
                        "title": title,
                        "subtitle": artist,
                        "summary": summary,
                        "source_url": source_url,
                        "provider": "youtube_music",
                    }
                )
                if len(results) >= limit:
                    return results
        return results

    @staticmethod
    def _compose_fashion_search_phrase(*, base_query: str, term: str) -> str:
        token_pattern = re.compile(r"[0-9a-zA-Z가-힣]+")
        base_tokens = token_pattern.findall(str(base_query or ""))
        term_tokens = token_pattern.findall(str(term or ""))

        merged: list[str] = []
        for token in term_tokens + base_tokens:
            if token and token not in merged:
                merged.append(token)

        fallback_map: dict[str, list[str]] = {
            "아우터": ["아우터", "바람막이", "후드집업"],
            "상의": ["상의", "기능성", "반팔"],
            "하의": ["하의", "조거팬츠", "슬랙스"],
            "신발": ["신발", "러닝화", "스니커즈"],
            "가방": ["가방", "백팩", "크로스백"],
        }
        if merged:
            first = merged[0]
            if first in fallback_map:
                for extra in fallback_map[first]:
                    if extra not in merged:
                        merged.append(extra)

        final_tokens = merged[:4] if merged else ["애슬레저", "조거팬츠"]
        return " ".join(final_tokens)

    @staticmethod
    def _extract_steam_price_text(raw_price: Any) -> str:
        if not isinstance(raw_price, dict):
            return ""
        final = raw_price.get("final")
        currency = str(raw_price.get("currency") or "").strip()
        try:
            final_int = int(final)
        except (TypeError, ValueError):
            return ""
        if final_int <= 0:
            return "무료"
        if currency.upper() == "KRW":
            return f"{final_int:,} KRW"
        return f"{final_int:,} {currency}".strip()

    @staticmethod
    def _normalize_query(query: str) -> str:
        normalized = re.sub(r"\s+", " ", (query or "").strip())
        normalized = re.sub(
            r"(추천해줘|추천해 줘|추천|찾아줘|골라줘|뭐가|무슨|읽을까|보는거|보는 건|어떤가|어때|괜찮아|살까|구매|재생|틀어줘|들려줘|play|listen)",
            " ",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized or str(query or "").strip()

    @classmethod
    def _normalize_fashion_query(cls, query: str) -> str:
        normalized = cls._normalize_query(query).lower()
        normalized = normalized.replace("애슬래저", "애슬레저")
        normalized = normalized.replace("애슬레져", "애슬레저")
        normalized = normalized.replace("내 성향에 맞는", " ")
        normalized = normalized.replace("성향에 맞는", " ")
        normalized = normalized.replace("내게 맞는", " ")
        normalized = normalized.replace("나에게 맞는", " ")
        normalized = normalized.replace("성향 기반", " ")
        remove_tokens = (
            "무신사에서",
            "무신사",
            "musinsa",
            "29cm에서",
            "29cm",
            "스타일로",
            "스타일",
            "에서",
            "나한테",
            "어울리는",
            "옷",
            "코디",
            "해줘",
            "추천",
            "골라",
            "찾아",
            "좀",
            "내",
            "나",
            "저",
            "성향",
            "맞는",
            "기반",
        )
        for token in remove_tokens:
            normalized = normalized.replace(token, " ")
        normalized = re.sub(r"[^0-9a-zA-Z가-힣\s]", " ", normalized)
        normalized = re.sub(r"\s+", " ", normalized).strip()
        return normalized or "애슬레저"

    @staticmethod
    def _derive_fashion_style_terms(normalized_query: str) -> list[str]:
        lowered = (normalized_query or "").lower()
        explicit_terms: list[str] = []
        for token in (
            "아우터",
            "상의",
            "하의",
            "신발",
            "가방",
            "레깅스",
            "조거 팬츠",
            "크롭 집업",
            "바람막이",
            "러닝화",
            "스니커즈",
            "후드",
            "맨투맨",
            "슬랙스",
            "백팩",
        ):
            if token in lowered:
                explicit_terms.append(token)

        if explicit_terms:
            return explicit_terms[:5]

        if any(token in lowered for token in ("애슬", "athleisure", "러닝", "운동")):
            return ["레깅스", "조거 팬츠", "크롭 집업", "바람막이", "러닝화"]
        if any(token in lowered for token in ("미니멀", "minimal")):
            return ["무지 맨투맨", "슬림 팬츠", "단색 후드", "베이직 아우터", "화이트 스니커즈"]

        return ["아우터", "상의", "하의", "신발", "가방"]

    @classmethod
    def _build_book_queries(cls, query: str) -> list[str]:
        base = cls._normalize_query(query)
        variants = [base, f"intitle:{base}", query.strip()]
        deduped: list[str] = []
        seen: set[str] = set()
        for item in variants:
            value = re.sub(r"\s+", " ", str(item or "").strip())
            if not value:
                continue
            lowered = value.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            deduped.append(value)
        return deduped

    @classmethod
    def _build_game_queries(cls, query: str) -> list[str]:
        base = cls._normalize_query(query)
        variants = [base, query.strip()]
        deduped: list[str] = []
        seen: set[str] = set()
        for item in variants:
            value = re.sub(r"\s+", " ", str(item or "").strip())
            if not value:
                continue
            lowered = value.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            deduped.append(value)
        return deduped

    @classmethod
    def _build_music_queries(cls, query: str) -> list[str]:
        base = cls._normalize_query(query)
        variants = [base, query.strip()]
        deduped: list[str] = []
        seen: set[str] = set()
        for item in variants:
            value = re.sub(r"\s+", " ", str(item or "").strip())
            if not value:
                continue
            lowered = value.lower()
            if lowered in seen:
                continue
            seen.add(lowered)
            deduped.append(value)
        return deduped

    def _fallback_catalog(self, *, category: str, query: str, limit: int) -> list[dict[str, Any]]:
        pool_key = self._fallback_pool_key(category=category, query=query)
        if category == BOOK_CATEGORY:
            pool = FALLBACK_BOOKS.get(pool_key) or FALLBACK_BOOKS["default"]
        elif category == GAME_CATEGORY:
            pool = FALLBACK_GAMES.get(pool_key) or FALLBACK_GAMES["default"]
        else:
            return []

        results: list[dict[str, Any]] = []
        for item in pool[:limit]:
            results.append(
                {
                    "category": category,
                    "title": item["title"],
                    "subtitle": item.get("subtitle", ""),
                    "summary": item.get("summary", ""),
                    "source_url": "",
                    "provider": "fallback_catalog",
                }
            )
        return results

    @staticmethod
    def _fallback_pool_key(*, category: str, query: str) -> str:
        lowered = (query or "").lower()
        if category == BOOK_CATEGORY:
            if any(token in lowered for token in ("자기계발", "습관", "성장", "동기")):
                return "selfdev"
            if any(token in lowered for token in ("심리", "감정", "마음", "관계")):
                return "psychology"
            if any(token in lowered for token in ("개발", "코딩", "프로그래밍", "기술")):
                return "development"
            return "default"

        if any(token in lowered for token in ("힐링", "캐주얼", "농장", "여유")):
            return "healing"
        if any(token in lowered for token in ("전략", "카드", "턴제", "빌드")):
            return "strategy"
        return "default"

    def _http_get_json(self, *, base_url: str, query_params: dict[str, Any]) -> dict[str, Any]:
        query = urlencode({k: v for k, v in query_params.items() if v not in (None, "")})
        url = f"{base_url}?{query}" if query else base_url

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
                payload = response.read().decode("utf-8")
        except Exception as exc:
            logger.warning("Catalog search request failed: %s", exc)
            return {}
        if not payload:
            return {}
        try:
            decoded = json.loads(payload)
        except json.JSONDecodeError:
            logger.warning("Catalog search response is not valid JSON")
            return {}
        return decoded if isinstance(decoded, dict) else {}

    @staticmethod
    def _fallback_music_catalog(*, query: str, limit: int) -> list[dict[str, Any]]:
        encoded = quote_plus(query or "집중 음악")
        items = [
            {
                "category": MUSIC_CATEGORY,
                "title": "YouTube Music 검색",
                "subtitle": "YouTube Music",
                "summary": "검색 후 바로 재생할 수 있어요.",
                "source_url": f"https://music.youtube.com/search?q={encoded}",
                "provider": "youtube_music",
            },
            {
                "category": MUSIC_CATEGORY,
                "title": "Spotify 검색",
                "subtitle": "Spotify",
                "summary": "곡/아티스트/플레이리스트 검색 결과예요.",
                "source_url": f"https://open.spotify.com/search/{encoded}",
                "provider": "spotify",
            },
            {
                "category": MUSIC_CATEGORY,
                "title": "멜론 검색",
                "subtitle": "Melon",
                "summary": "국내 음원 중심으로 확인할 수 있어요.",
                "source_url": f"https://www.melon.com/search/total/index.htm?q={encoded}",
                "provider": "melon",
            },
        ]
        safe_limit = max(1, min(int(limit), 10))
        return items[:safe_limit]


def search_fashion_catalog(
    *,
    user_message: str,
    style: str = "",
    budget: str = "",
    size: str = "",
    fit: str = "",
    brand: str = "musinsa",
    limit: int = 5,
) -> dict[str, Any]:
    service = CatalogSearchService()
    safe_limit = max(1, min(int(limit), 10))

    normalized_brand = str(brand or "musinsa").strip().lower()
    if normalized_brand not in {"musinsa", "29cm", "naver_shopping"}:
        normalized_brand = "musinsa"

    query_parts = [
        str(user_message or "").strip(),
        str(style or "").strip(),
        str(budget or "").strip(),
        str(size or "").strip(),
        str(fit or "").strip(),
    ]
    base_query = " ".join(part for part in query_parts if part).strip() or "애슬레저"
    provider_hint = "무신사" if normalized_brand == "musinsa" else normalized_brand
    search_query = f"{provider_hint} {base_query}".strip()

    items = service.search(category=FASHION_CATEGORY, query=search_query, limit=safe_limit)
    normalized_items: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        normalized_items.append(
            {
                "category": FASHION_CATEGORY,
                "title": str(item.get("title", "")).strip(),
                "subtitle": str(item.get("subtitle", "")).strip(),
                "summary": str(item.get("summary", "")).strip(),
                "source_url": str(item.get("source_url", "")).strip(),
                "provider": str(item.get("provider", "")).strip(),
            }
        )

    if normalized_brand:
        filtered = [item for item in normalized_items if str(item.get("provider", "")).strip().lower() == normalized_brand]
        if filtered:
            normalized_items = filtered

    return {
        "category": FASHION_CATEGORY,
        "query": search_query,
        "brand": normalized_brand,
        "items": normalized_items[:safe_limit],
    }


@tool("infer_catalog_category_tool")
def infer_catalog_category_tool(message: str) -> str:
    """
    Infer catalog category from user message.
    Returns one of: book, game, fashion, music, or empty string.
    """
    return infer_catalog_category(message) or ""


@tool("catalog_search_tool")
def catalog_search_tool(category: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """
    Search catalog items for a given category/query.
    """
    normalized_category = str(category or "").strip().lower()
    safe_limit = max(1, min(int(limit), 10))
    service = CatalogSearchService()
    return service.search(category=normalized_category, query=str(query or ""), limit=safe_limit)


@tool("fashion_catalog_tool")
def fashion_catalog_tool(
    user_message: str,
    style: str = "",
    budget: str = "",
    size: str = "",
    fit: str = "",
    brand: str = "musinsa",
    limit: int = 5,
) -> dict[str, Any]:
    """
    Search fashion catalog candidates with structured constraints.
    """
    return search_fashion_catalog(
        user_message=str(user_message or ""),
        style=str(style or ""),
        budget=str(budget or ""),
        size=str(size or ""),
        fit=str(fit or ""),
        brand=str(brand or "musinsa"),
        limit=int(limit or 5),
    )


def build_langchain_catalog_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [infer_catalog_category_tool, catalog_search_tool, fashion_catalog_tool]


__all__ = [
    "BOOK_CATEGORY",
    "GAME_CATEGORY",
    "FASHION_CATEGORY",
    "MUSIC_CATEGORY",
    "infer_catalog_category",
    "is_catalog_search_request",
    "CatalogSearchService",
    "search_fashion_catalog",
    "infer_catalog_category_tool",
    "catalog_search_tool",
    "fashion_catalog_tool",
    "build_langchain_catalog_tools",
]
