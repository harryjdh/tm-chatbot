from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Any

from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.chat.tools.catalog import fashion_catalog_tool, search_fashion_catalog
from apps.chat.intent_gate import gate_intent, intent_gate_tool
from apps.chat.result_rerank import rerank_catalog_items, rerank_catalog_items_tool
from apps.chat.tools.web import WebSearchService
from apps.rrf import reciprocal_rank_fusion
from apps.rag.clients.interfaces import LLMEmbeddingClient

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ShoppingAgentResult:
    reply: str
    actions: list[dict[str, str]]
    items: list[dict[str, str]]


class ShoppingAgent:
    _KNOWN_BRANDS: tuple[str, ...] = (
        "무신사 스탠다드",
        "나이키",
        "아디다스",
        "뉴발란스",
        "아식스",
        "언더아머",
        "커버낫",
        "드로우핏",
        "디스이즈네버댓",
        "코드그라피",
    )
    _GENERIC_BRAND_TOKENS: tuple[str, ...] = (
        "남자",
        "여자",
        "남성",
        "여성",
        "코디",
        "룩",
        "스타일",
        "트렌드",
        "추천",
        "상의",
        "하의",
        "아우터",
        "신발",
        "가방",
    )
    _EDITORIAL_HINTS: tuple[str, ...] = (
        "코디",
        "룩",
        "가이드",
        "트렌드",
        "추천",
        "프로모션",
        "매거진",
        "스냅",
        "기획전",
    )

    def __init__(
        self,
        *,
        llm_client: LLMEmbeddingClient,
        enabled: bool = True,
        use_langchain: bool = True,
    ) -> None:
        self.llm_client = llm_client
        self.enabled = enabled
        self.langchain = LangChainBedrockJSONInvoker() if use_langchain else None
        self.web_search = WebSearchService()
        self.tools = [intent_gate_tool, fashion_catalog_tool, rerank_catalog_items_tool]

    def recommend(
        self,
        *,
        user_message: str,
        routed_intent: str,
        catalog_category: str,
        wants_personal_recommendation: bool,
        personal_context: str = "",
    ) -> ShoppingAgentResult | None:
        if not self.enabled:
            return None

        style_label, style_reason = self._recommend_style(
            user_message=user_message,
            personal_context=personal_context,
        )
        item_type = self._extract_item_type(user_message=user_message)

        resolved = self._resolve_items(
            user_message=user_message,
            routed_intent=routed_intent,
            catalog_category=catalog_category,
            wants_personal_recommendation=wants_personal_recommendation,
            style_label=style_label,
            item_type=item_type,
        )
        if not resolved:
            return None

        items = resolved.get("items", [])
        if not isinstance(items, list) or not items:
            return None

        normalized_items = self._normalize_items(items=items, style_label=style_label, item_type=item_type)
        if not normalized_items:
            return None

        reply = self._build_reply(
            style_label=style_label,
            style_reason=style_reason,
            item_type=item_type,
            items=normalized_items,
        )
        actions = self._build_actions(normalized_items)
        return ShoppingAgentResult(reply=reply, actions=actions, items=normalized_items)

    def _resolve_items(
        self,
        *,
        user_message: str,
        routed_intent: str,
        catalog_category: str,
        wants_personal_recommendation: bool,
        style_label: str,
        item_type: str,
    ) -> dict[str, Any] | None:
        gate = gate_intent(
            user_message=user_message,
            routed_intent=routed_intent,
            catalog_category=catalog_category,
            wants_personal_recommendation=wants_personal_recommendation,
        )
        if str(gate.get("intent", "")).upper() != "CATALOG_SEARCH":
            return None
        if str(gate.get("category", "")).lower() != "fashion":
            return None

        live_candidates = self._search_live_candidates(style_label=style_label, item_type=item_type, user_message=user_message)
        catalog_candidates = self._resolve_catalog_candidates(
            user_message=user_message,
            routed_intent=routed_intent,
            catalog_category=catalog_category,
            wants_personal_recommendation=wants_personal_recommendation,
            style_label=style_label,
            item_type=item_type,
        )
        fused_items = self._fuse_ranked_candidates(
            live_candidates=live_candidates,
            catalog_candidates=catalog_candidates,
            user_message=user_message,
            style_label=style_label,
            item_type=item_type,
        )
        if fused_items:
            return {"items": fused_items}
        if live_candidates and not catalog_candidates:
            return {"items": live_candidates}
        if catalog_candidates:
            return {"items": catalog_candidates}

        if self.langchain and self.langchain.available:
            payload = self._resolve_items_via_tool_calling(
                user_message=user_message,
                routed_intent=routed_intent,
                catalog_category=catalog_category,
                wants_personal_recommendation=wants_personal_recommendation,
                style_label=style_label,
                item_type=item_type,
            )
            if payload is not None and isinstance(payload.get("items"), list) and payload.get("items"):
                return payload

        fashion_payload = search_fashion_catalog(
            user_message=f"{user_message} {style_label} {item_type}".strip(),
            style=style_label,
            fit="레귤러",
            brand="musinsa",
            limit=5,
        )
        raw_items = fashion_payload.get("items", [])
        reranked_items = rerank_catalog_items(
            items=raw_items if isinstance(raw_items, list) else [],
            user_message=f"{user_message} {style_label} {item_type}",
            category="fashion",
            preferred_provider="musinsa",
            top_k=5,
        )
        return {"items": reranked_items}

    def _resolve_catalog_candidates(
        self,
        *,
        user_message: str,
        routed_intent: str,
        catalog_category: str,
        wants_personal_recommendation: bool,
        style_label: str,
        item_type: str,
    ) -> list[dict[str, Any]]:
        if self.langchain and self.langchain.available:
            payload = self._resolve_items_via_tool_calling(
                user_message=user_message,
                routed_intent=routed_intent,
                catalog_category=catalog_category,
                wants_personal_recommendation=wants_personal_recommendation,
                style_label=style_label,
                item_type=item_type,
            )
            if payload is not None and isinstance(payload.get("items"), list) and payload.get("items"):
                return [item for item in payload.get("items", []) if isinstance(item, dict)]

        fashion_payload = search_fashion_catalog(
            user_message=f"{user_message} {style_label} {item_type}".strip(),
            style=style_label,
            brand="musinsa",
            limit=5,
        )
        raw_items = fashion_payload.get("items", [])
        return rerank_catalog_items(
            items=raw_items if isinstance(raw_items, list) else [],
            user_message=f"{user_message} {style_label} {item_type}",
            category="fashion",
            preferred_provider="musinsa",
            top_k=5,
        )

    def _fuse_ranked_candidates(
        self,
        *,
        live_candidates: list[dict[str, Any]],
        catalog_candidates: list[dict[str, Any]],
        user_message: str,
        style_label: str,
        item_type: str,
    ) -> list[dict[str, Any]]:
        if not live_candidates or not catalog_candidates:
            return []

        fused_items = reciprocal_rank_fusion(
            [live_candidates, catalog_candidates],
            key=self._candidate_key,
            top_k=10,
        )
        return rerank_catalog_items(
            items=[item for item in fused_items if isinstance(item, dict)],
            user_message=f"{user_message} {style_label} {item_type}".strip(),
            category="fashion",
            preferred_provider="musinsa",
            top_k=5,
        )

    @staticmethod
    def _candidate_key(item: dict[str, Any]) -> str:
        if not isinstance(item, dict):
            return ""
        return str(item.get("source_url", "")).strip() or str(item.get("url", "")).strip()

    def _resolve_items_via_tool_calling(
        self,
        *,
        user_message: str,
        routed_intent: str,
        catalog_category: str,
        wants_personal_recommendation: bool,
        style_label: str,
        item_type: str,
    ) -> dict[str, Any] | None:
        if not self.langchain or not self.langchain.available:
            return None

        system_prompt = (
            "You are a shopping-tool orchestrator for TamaCoach.\n"
            "Rules:\n"
            "1) Always call intent_gate_tool first.\n"
            "2) If intent is CATALOG_SEARCH and category is fashion, call fashion_catalog_tool.\n"
            "3) Then call rerank_catalog_items_tool with preferred_provider=musinsa.\n"
            "4) Return JSON only: {\"handled\": true|false}.\n"
        )
        user_prompt = (
            f"user_message: {user_message}\n"
            f"routed_intent: {routed_intent}\n"
            f"catalog_category: {catalog_category}\n"
            f"wants_personal_recommendation: {str(bool(wants_personal_recommendation)).lower()}\n"
            f"style: {style_label}\n"
            f"item_type: {item_type}\n"
        )

        payload, tool_logs = self.langchain.invoke_with_tools(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            tools=self.tools,
            temperature=0.0,
            max_tokens=300,
            max_rounds=3,
        )

        gate_output: dict[str, Any] = {}
        fashion_output: dict[str, Any] = {}
        rerank_output: dict[str, Any] = {}
        for call in tool_logs:
            name = str(call.get("name", "")).strip()
            output = call.get("output")
            if name == "intent_gate_tool" and isinstance(output, dict):
                gate_output = output
            elif name == "fashion_catalog_tool" and isinstance(output, dict):
                fashion_output = output
            elif name == "rerank_catalog_items_tool" and isinstance(output, dict):
                rerank_output = output

        gate_intent_value = str(gate_output.get("intent", "")).upper()
        gate_category_value = str(gate_output.get("category", "")).lower()
        if gate_intent_value and (gate_intent_value != "CATALOG_SEARCH" or gate_category_value != "fashion"):
            return None

        if isinstance(rerank_output.get("items"), list) and rerank_output.get("items"):
            return {"items": rerank_output.get("items", [])}
        if isinstance(fashion_output.get("items"), list) and fashion_output.get("items"):
            return {"items": fashion_output.get("items", [])}
        if isinstance(payload, dict) and isinstance(payload.get("items"), list) and payload.get("items"):
            return {"items": payload.get("items", [])}
        return None

    def _search_live_candidates(self, *, style_label: str, item_type: str, user_message: str) -> list[dict[str, str]]:
        if not bool(getattr(self.web_search, "enabled", False)):
            return []

        candidates: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        query_variants = self._build_live_product_queries(
            style_label=style_label,
            item_type=item_type,
            user_message=user_message,
        )
        for query in query_variants:
            try:
                web_items = self.web_search.search(query=query, category="fashion", limit=8)
            except Exception:
                logger.exception("Live fashion web search failed")
                continue

            for raw in web_items:
                if not isinstance(raw, dict):
                    continue
                url = str(raw.get("url", "")).strip()
                title = str(raw.get("title", "")).strip()
                snippet = str(raw.get("snippet", "")).strip()
                if not url or not title:
                    continue
                if "musinsa.com" not in url.lower():
                    continue
                if not self._is_musinsa_product_candidate(url=url, title=title, snippet=snippet, item_type=item_type):
                    continue
                if url in seen_urls:
                    continue
                seen_urls.add(url)

                brand, product_name = self._split_brand_product(title=title)
                candidates.append(
                    {
                        "brand": brand,
                        "product_name": product_name,
                        "title": title,
                        "summary": snippet or f"{style_label} {item_type} 후보",
                        "source_url": url,
                        "provider": "musinsa",
                    }
                )
                if len(candidates) >= 5:
                    return candidates

        if candidates:
            return candidates

        fallback_titles = self._fallback_product_titles(style_label=style_label, item_type=item_type)
        fallback_candidates: list[dict[str, str]] = []
        for brand, product_name in fallback_titles:
            q = f"{brand} {product_name}".strip()
            fallback_candidates.append(
                {
                    "brand": brand,
                    "product_name": product_name,
                    "title": f"{brand} {product_name}",
                    "summary": f"{style_label} {item_type} 스타일 후보",
                    "source_url": f"https://www.musinsa.com/search/musinsa/integration?q={self._url_encode(q)}",
                    "provider": "musinsa",
                }
            )
        return fallback_candidates

    @staticmethod
    def _build_live_product_queries(*, style_label: str, item_type: str, user_message: str) -> list[str]:
        # Use multiple product-path variants to improve recall on search engines.
        base = f"{style_label} {item_type} {user_message}".strip()
        variants = [
            f"site:musinsa.com/products {base}",
            f"site:musinsa.com/app/goods {base}",
            f"site:musinsa.com/goods {base}",
            f"site:musinsa.com {base} 상품",
        ]
        deduped: list[str] = []
        seen: set[str] = set()
        for query in variants:
            normalized = re.sub(r"\s+", " ", str(query or "").strip())
            lowered = normalized.lower()
            if not normalized or lowered in seen:
                continue
            seen.add(lowered)
            deduped.append(normalized)
        return deduped

    @staticmethod
    def _split_brand_product(*, title: str) -> tuple[str, str]:
        cleaned = re.sub(r"\s+", " ", str(title or "")).strip()
        cleaned = re.sub(r"\|\s*무신사.*$", "", cleaned, flags=re.IGNORECASE).strip()

        known_brand = ShoppingAgent._extract_known_brand(cleaned)
        if known_brand:
            remainder = re.sub(re.escape(known_brand), "", cleaned, flags=re.IGNORECASE).strip(" -|/:")
            if remainder:
                return known_brand, remainder

        for sep in (" | ", " - ", " / ", " : "):
            if sep in cleaned:
                left, right = cleaned.split(sep, 1)
                brand = left.strip()
                product = right.strip()
                if brand and product and ShoppingAgent._is_valid_brand_candidate(brand):
                    return brand, product
        tokens = cleaned.split()
        if len(tokens) >= 2 and ShoppingAgent._is_valid_brand_candidate(tokens[0]):
            return tokens[0], " ".join(tokens[1:])
        return "무신사", cleaned or "상품 후보"

    @staticmethod
    def _fallback_product_titles(*, style_label: str, item_type: str) -> list[tuple[str, str]]:
        if style_label == "미니멀":
            base = [
                ("무신사 스탠다드", f"미니멀 {item_type}"),
                ("커버낫", f"베이식 {item_type}"),
                ("드로우핏", f"레귤러 핏 {item_type}"),
            ]
        elif style_label == "애슬레저":
            base = [
                ("아디다스", f"액티브 {item_type}"),
                ("나이키", f"트레이닝 {item_type}"),
                ("언더아머", f"기능성 {item_type}"),
            ]
        else:
            base = [
                ("무신사 스탠다드", f"{style_label} {item_type}"),
                ("커버낫", f"{style_label} {item_type}"),
                ("디스이즈네버댓", f"{style_label} {item_type}"),
            ]
        return base

    @staticmethod
    def _recommend_style(*, user_message: str, personal_context: str) -> tuple[str, str]:
        lowered = f"{user_message} {personal_context}".lower()

        if "미니멀" in lowered:
            return "미니멀", "분석형/실용 성향에 맞춰 군더더기 없는 실루엣을 우선 추천했어요."
        if "스트릿" in lowered:
            return "스트릿", "자기표현이 분명한 스타일 선호로 스트릿 무드를 우선 추천했어요."
        if "애슬레저" in lowered or "러닝" in lowered or "운동" in lowered:
            return "애슬레저", "활동성과 일상 활용도를 함께 가져갈 수 있어 애슬레저를 우선 추천했어요."

        if any(token in lowered for token in ("intj", "논리", "전략", "실용", "분석")):
            return "미니멀", "INTJ/실용 성향에 맞춰 미니멀 스타일을 기본값으로 추천했어요."
        if any(token in lowered for token in ("외향", "활동", "운동", "에너지")):
            return "애슬레저", "활동 성향을 반영해 애슬레저 스타일을 기본값으로 추천했어요."
        return "미니멀", "기본 추천으로 활용도 높은 미니멀 스타일을 우선 제안했어요."

    @staticmethod
    def _extract_item_type(*, user_message: str) -> str:
        lowered = str(user_message or "").lower()
        mapping = (
            ("아우터", ("아우터", "outer", "자켓", "재킷", "점퍼", "코트")),
            ("상의", ("상의", "top", "티셔츠", "셔츠", "맨투맨", "후드")),
            ("하의", ("하의", "bottom", "팬츠", "바지", "슬랙스", "조거")),
            ("신발", ("신발", "슈즈", "스니커즈", "운동화", "러닝화")),
            ("가방", ("가방", "백", "백팩", "크로스백")),
        )
        for item_type, tokens in mapping:
            if any(token in lowered for token in tokens):
                return item_type
        return "아우터"

    @staticmethod
    def _normalize_items(*, items: list[dict[str, Any]], style_label: str, item_type: str) -> list[dict[str, str]]:
        normalized: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        for raw in items:
            if not isinstance(raw, dict):
                continue
            title = str(raw.get("title", "")).strip()
            summary = str(raw.get("summary", "")).strip()
            url = str(raw.get("source_url", "")).strip() or str(raw.get("url", "")).strip()
            provider = str(raw.get("provider", "")).strip()
            brand = str(raw.get("brand", "")).strip()
            product_name = str(raw.get("product_name", "")).strip()

            if not title and brand and product_name:
                title = f"{brand} {product_name}"
            if not url or not title:
                continue
            if url in seen_urls:
                continue
            seen_urls.add(url)

            if not brand or not product_name:
                guessed_brand, guessed_product = ShoppingAgent._split_brand_product(title=title)
                brand = brand or guessed_brand
                product_name = product_name or guessed_product

            if not ShoppingAgent._is_valid_brand_candidate(brand):
                brand = "무신사"

            if not summary:
                summary = f"{style_label} {item_type} 스타일 후보"
            summary = re.sub(r"\s+", " ", summary).strip()

            normalized.append(
                {
                    "title": title,
                    "brand": brand,
                    "product_name": product_name,
                    "summary": summary,
                    "source_url": url,
                    "provider": provider or "musinsa",
                }
            )
            if len(normalized) >= 5:
                break
        return normalized

    @staticmethod
    def _is_musinsa_product_candidate(*, url: str, title: str, snippet: str, item_type: str) -> bool:
        lower_url = str(url or "").lower()
        if not ShoppingAgent._is_musinsa_product_url(lower_url):
            return False
        combined = f"{title} {snippet}".strip().lower()
        if any(token in combined for token in ShoppingAgent._EDITORIAL_HINTS):
            return False
        if item_type and item_type.lower() not in combined and "상품" not in combined:
            # Allow product urls even when title text is sparse.
            return True
        return True

    @staticmethod
    def _is_musinsa_product_url(url: str) -> bool:
        lower_url = str(url or "").lower()
        return any(token in lower_url for token in ("/products/", "/app/goods/", "/goods/"))

    @staticmethod
    def _is_valid_brand_candidate(value: str) -> bool:
        token = re.sub(r"\s+", " ", str(value or "")).strip()
        if not token:
            return False
        lowered = token.lower()
        if any(generic in lowered for generic in ShoppingAgent._GENERIC_BRAND_TOKENS):
            return False
        if len(token) <= 1:
            return False
        return True

    @staticmethod
    def _extract_known_brand(text: str) -> str:
        lowered = str(text or "").lower()
        for brand in ShoppingAgent._KNOWN_BRANDS:
            if brand.lower() in lowered:
                return brand
        return ""

    @staticmethod
    def _build_reply(*, style_label: str, style_reason: str, item_type: str, items: list[dict[str, str]]) -> str:
        lines = [
            "## 성향 기반 스타일 추천",
            "",
            f"- 추천 스타일: **{style_label}**",
            f"- 추천 근거: {style_reason}",
            f"- 추천 아이템 타입: **{item_type}**",
            "",
            "### 브랜드/상품 후보",
        ]
        for item in items[:5]:
            brand = item.get("brand", "").strip() or "브랜드 미상"
            product_name = item.get("product_name", "").strip() or item.get("title", "상품 후보")
            url = item.get("source_url", "").strip()
            summary = item.get("summary", "").strip()
            detail_parts = [f"**브랜드:** {brand}", f"**상품명:** {product_name}"]
            if summary:
                detail_parts.append(f"요약: {summary[:120]}")
            if url:
                detail_parts.append(f"[바로 보기]({url})")
            lines.append("- " + " · ".join(detail_parts))
        lines.extend(
            [
                "",
                "원하면 예산/사이즈/핏(슬림·레귤러·오버핏) 기준으로 3개만 다시 압축해서 추천해드릴게요.",
            ]
        )
        return "\n".join(lines).strip()

    @staticmethod
    def _build_actions(items: list[dict[str, str]]) -> list[dict[str, str]]:
        actions: list[dict[str, str]] = []
        for item in items[:5]:
            brand = str(item.get("brand", "")).strip()
            product = str(item.get("product_name", "")).strip() or str(item.get("title", "")).strip() or "상품 후보"
            url = str(item.get("source_url", "")).strip()
            if not url:
                continue
            label = f"{brand} {product}".strip() if brand else product
            actions.append(
                {
                    "category": "fashion_pick",
                    "type": "open_url",
                    "label": f"{label} 보기",
                    "url": url,
                }
            )
        return actions

    @staticmethod
    def _url_encode(value: str) -> str:
        try:
            from urllib.parse import quote_plus

            return quote_plus(value)
        except Exception:
            return value
