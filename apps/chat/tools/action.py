from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote_plus

try:
    from langchain_core.tools import tool

    _LANGCHAIN_TOOL_AVAILABLE = True
except Exception:  # pragma: no cover - optional runtime dependency
    _LANGCHAIN_TOOL_AVAILABLE = False

    def tool(*_args, **_kwargs):  # type: ignore[no-redef]
        def _decorator(func):
            return func

        return _decorator


ACTION_MOVIE_BOOKING = "movie_booking"
ACTION_BOOK_PURCHASE = "book_purchase"
ACTION_GAME_INSTALL = "game_install"
ACTION_MUSIC_PLAY = "music_play"


def detect_action_category(message: str) -> str | None:
    lowered = (message or "").lower()

    movie_tokens = ("영화", "movie", "cinema")
    book_tokens = ("책", "도서", "전자책", "ebook", "book", "novel")
    game_tokens = ("게임", "game", "steam", "playstation", "xbox", "switch")
    music_tokens = ("노래", "음악", "뮤직", "song", "music", "playlist", "플레이리스트")

    booking_tokens = ("예매", "예약", "티켓", "ticket", "book")
    purchase_tokens = ("구매", "사고", "결제", "buy", "order")
    install_tokens = ("설치", "다운", "다운로드", "download", "install")
    watch_tokens = ("볼래", "보고 싶", "보려", "볼까", "watch")

    # Explicit execution intent only.
    play_tokens = ("틀어줘", "재생", "들려줘", "듣고 싶", "play", "열어줘", "링크", "바로가기")
    recommendation_tokens = ("추천", "추천해줘", "추천해 줘", "recommend", "recommendation")

    if _has_any(lowered, movie_tokens) and (
        _has_any(lowered, booking_tokens)
        or _has_any(lowered, purchase_tokens)
        or _has_any(lowered, watch_tokens)
        or _has_any(lowered, play_tokens)
    ):
        return ACTION_MOVIE_BOOKING
    if _has_any(lowered, booking_tokens) and not _has_any(lowered, book_tokens) and not _has_any(lowered, game_tokens):
        return ACTION_MOVIE_BOOKING
    if _has_any(lowered, watch_tokens) and not _has_any(lowered, book_tokens) and not _has_any(lowered, game_tokens):
        return ACTION_MOVIE_BOOKING

    # "에스파 위플래쉬 재생해줘" 같이 장르 키워드가 없어도,
    # 재생 의도만 명확하면 음악 재생 액션으로 본다.
    if _has_any(lowered, play_tokens):
        if _has_any(lowered, movie_tokens):
            return ACTION_MOVIE_BOOKING
        if not _has_any(lowered, game_tokens) and not _has_any(lowered, book_tokens):
            return ACTION_MUSIC_PLAY

    # Do not shortcut recommendation requests to action links.
    if _has_any(lowered, music_tokens):
        if _has_any(lowered, play_tokens):
            return ACTION_MUSIC_PLAY
        if _has_any(lowered, recommendation_tokens):
            return None

    if _has_any(lowered, game_tokens) and (_has_any(lowered, install_tokens) or _has_any(lowered, purchase_tokens)):
        return ACTION_GAME_INSTALL
    if _has_any(lowered, book_tokens) and _has_any(lowered, purchase_tokens):
        return ACTION_BOOK_PURCHASE
    if _has_any(lowered, install_tokens) and not _has_any(lowered, movie_tokens) and not _has_any(lowered, book_tokens):
        if "앱 설치" not in lowered and "application" not in lowered:
            return ACTION_GAME_INSTALL
    if _has_any(lowered, purchase_tokens) and not _has_any(lowered, movie_tokens) and not _has_any(lowered, game_tokens):
        return ACTION_BOOK_PURCHASE

    return None


def build_action_items(
    *,
    category: str | None,
    user_message: str,
    catalog_items: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    if category == ACTION_MOVIE_BOOKING:
        return _build_movie_booking_actions(user_message=user_message)
    if category == ACTION_BOOK_PURCHASE:
        return _build_book_purchase_actions(user_message=user_message, catalog_items=catalog_items or [])
    if category == ACTION_GAME_INSTALL:
        return _build_game_install_actions(user_message=user_message, catalog_items=catalog_items or [])
    if category == ACTION_MUSIC_PLAY:
        return _build_music_play_actions(user_message=user_message)
    return []


def _build_movie_booking_actions(*, user_message: str) -> list[dict[str, str]]:
    query = _extract_query(
        user_message,
        remove_tokens=("영화", "예매", "예약", "티켓", "해줘", "해 줘", "하고", "싶어", "보고", "볼래", "상영"),
    )

    items: list[dict[str, str]] = []
    if query:
        items.append(
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": f"상영 정보 검색: {query}",
                "url": f"https://search.naver.com/search.naver?where=nexearch&query={quote_plus(query + ' 상영시간')}",
            }
        )
    else:
        items.append(
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": "현재 상영작 검색",
                "url": "https://search.naver.com/search.naver?where=nexearch&query=현재+상영+영화",
            }
        )

    items.extend(
        [
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": "CGV 예매",
                "url": "https://m.cgv.co.kr/WebAPP/Ticketing/",
            },
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": "롯데시네마 예매",
                "url": "https://www.lottecinema.co.kr/NLCHS/Ticketing",
            },
            {
                "category": ACTION_MOVIE_BOOKING,
                "type": "open_url",
                "label": "메가박스 예매",
                "url": "https://www.megabox.co.kr/booking",
            },
        ]
    )

    if query:
        items.extend(
            [
                {
                    "category": ACTION_MOVIE_BOOKING,
                    "type": "open_url",
                    "label": "Netflix 검색",
                    "url": f"https://www.netflix.com/search?q={quote_plus(query)}",
                },
                {
                    "category": ACTION_MOVIE_BOOKING,
                    "type": "open_url",
                    "label": "Watcha 검색",
                    "url": f"https://watcha.com/search?query={quote_plus(query)}",
                },
                {
                    "category": ACTION_MOVIE_BOOKING,
                    "type": "open_url",
                    "label": "JustWatch 검색",
                    "url": f"https://www.justwatch.com/kr/search?q={quote_plus(query)}",
                },
            ]
        )
    else:
        items.extend(
            [
                {
                    "category": ACTION_MOVIE_BOOKING,
                    "type": "open_url",
                    "label": "Netflix 홈",
                    "url": "https://www.netflix.com/browse",
                },
                {
                    "category": ACTION_MOVIE_BOOKING,
                    "type": "open_url",
                    "label": "Watcha 홈",
                    "url": "https://watcha.com/",
                },
            ]
        )

    return items


def _build_book_purchase_actions(*, user_message: str, catalog_items: list[dict[str, str]]) -> list[dict[str, str]]:
    preferred_title = ""
    if catalog_items:
        preferred_title = str(catalog_items[0].get("title", "")).strip()

    query = preferred_title or _extract_query(
        user_message,
        remove_tokens=(
            "책",
            "도서",
            "구매",
            "사고",
            "결제",
            "해줘",
            "해 줘",
            "찾아",
            "추천",
            "하고",
            "싶어",
            "원해",
            "원합니다",
        ),
    )
    if not query:
        query = "자기계발"

    return [
        {
            "category": ACTION_BOOK_PURCHASE,
            "type": "open_url",
            "label": "교보문고 구매",
            "url": f"https://search.kyobobook.co.kr/search?keyword={quote_plus(query)}",
        },
        {
            "category": ACTION_BOOK_PURCHASE,
            "type": "open_url",
            "label": "알라딘 구매",
            "url": f"https://www.aladin.co.kr/search/wsearchresult.aspx?SearchTarget=All&SearchWord={quote_plus(query)}",
        },
    ]


def _build_game_install_actions(*, user_message: str, catalog_items: list[dict[str, str]]) -> list[dict[str, str]]:
    steam_store_url = ""
    for item in catalog_items:
        source_url = str(item.get("source_url", "")).strip()
        if "store.steampowered.com/app/" in source_url:
            steam_store_url = source_url
            break

    query = _extract_query(
        user_message,
        remove_tokens=("게임", "설치", "다운", "해줘", "해 줘", "추천", "찾아", "하고", "싶어"),
    )
    if not query:
        query = "steam game"

    if steam_store_url:
        app_id = _extract_steam_app_id(steam_store_url)
        actions: list[dict[str, str]] = [
            {
                "category": ACTION_GAME_INSTALL,
                "type": "open_url",
                "label": "Steam 스토어 열기",
                "url": steam_store_url,
            }
        ]
        if app_id:
            actions.insert(
                0,
                {
                    "category": ACTION_GAME_INSTALL,
                    "type": "open_url",
                    "label": "Steam 설치 실행",
                    "url": f"steam://install/{app_id}",
                },
            )
        actions.append(
            {
                "category": ACTION_GAME_INSTALL,
                "type": "open_url",
                "label": "Play Store 검색",
                "url": f"https://play.google.com/store/search?q={quote_plus(query)}&c=apps",
            }
        )
        return actions

    return [
        {
            "category": ACTION_GAME_INSTALL,
            "type": "open_url",
            "label": "Steam 검색",
            "url": f"https://store.steampowered.com/search/?term={quote_plus(query)}",
        },
        {
            "category": ACTION_GAME_INSTALL,
            "type": "open_url",
            "label": "Play Store 검색",
            "url": f"https://play.google.com/store/search?q={quote_plus(query)}&c=apps",
        },
    ]


def _build_music_play_actions(*, user_message: str) -> list[dict[str, str]]:
    query = _extract_query(
        user_message,
        remove_tokens=(
            "노래",
            "음악",
            "뮤직",
            "플레이리스트",
            "추천",
            "추천해줘",
            "추천해 줘",
            "틀어줘",
            "재생",
            "듣고 싶어",
            "들려줘",
            "해줘",
            "해 줘",
        ),
    )
    if not query:
        query = "집중 음악"

    return [
        {
            "category": ACTION_MUSIC_PLAY,
            "type": "open_url",
            "label": "YouTube Music 검색",
            "url": f"https://music.youtube.com/search?q={quote_plus(query)}",
        },
        {
            "category": ACTION_MUSIC_PLAY,
            "type": "open_url",
            "label": "Spotify 검색",
            "url": f"https://open.spotify.com/search/{quote_plus(query)}",
        },
        {
            "category": ACTION_MUSIC_PLAY,
            "type": "open_url",
            "label": "멜론 검색",
            "url": f"https://www.melon.com/search/total/index.htm?q={quote_plus(query)}",
        },
    ]


def _extract_steam_app_id(url: str) -> str:
    match = re.search(r"/app/(\d+)", url or "")
    return match.group(1) if match else ""


def _extract_query(message: str, *, remove_tokens: tuple[str, ...]) -> str:
    text = re.sub(r"\s+", " ", str(message or "").strip())
    for token in remove_tokens:
        text = re.sub(re.escape(token), " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[?!.]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _has_any(text: str, tokens: tuple[str, ...]) -> bool:
    return any(token in text for token in tokens)


@tool("detect_action_category_tool")
def detect_action_category_tool(message: str) -> str:
    """
    Detect action category from a user request.

    Returns one of:
    - movie_booking
    - book_purchase
    - game_install
    - music_play
    - empty string when no action intent is detected
    """
    return detect_action_category(message) or ""


@tool("build_action_items_tool")
def build_action_items_tool(category: str, user_message: str) -> list[dict[str, str]]:
    """
    Build action link items from category and user message.
    """
    return build_action_items(
        category=category or None,
        user_message=user_message,
        catalog_items=[],
    )


def build_langchain_action_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [detect_action_category_tool, build_action_items_tool]


__all__ = [
    "ACTION_MOVIE_BOOKING",
    "ACTION_BOOK_PURCHASE",
    "ACTION_GAME_INSTALL",
    "ACTION_MUSIC_PLAY",
    "detect_action_category",
    "build_action_items",
    "detect_action_category_tool",
    "build_action_items_tool",
    "build_langchain_action_tools",
]
