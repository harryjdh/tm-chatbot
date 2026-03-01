# 챗봇/에이전트/Tool/RAG 보고서 (tm-backend 기준)

기준 코드베이스: `C:\Users\DS27\Desktop\tm-backend`
작성일: 2026-02-25

## 1. 개요
현재 챗봇은 **오케스트레이터(ChatService) + 멀티 에이전트 + LangChain tool-calling + pgvector RAG** 구조로 구성되어 있습니다.

핵심 근거 파일:
- `apps/chat/services.py:38`
- `apps/chat/agents/agent_hub.py:13`
- `apps/chat/agents/langchain_runtime.py:20`
- `apps/chat/tools/registry.py:12`
- `apps/rag/retriever.py:23`
- `apps/rag/ingest.py:19`

## 2. 에이전트 구조
### 2.1 구성
- `ActivityRecommendationAgent` (`apps/chat/activity_agent.py:28`)
- `QuestCoachAgent` (`apps/chat/agents/quest_coach_agent.py:18`)
- `WeeklyReviewAgent` (`apps/chat/agents/weekly_review_agent.py:17`)
- `SafetyGuardAgent` (`apps/chat/agents/safety_guard_agent.py:20`)
- `ShoppingAgent` (`apps/chat/agents/shopping_agent.py:25`)

환경변수로 에이전트 활성/비활성 제어:
- `CHAT_AGENT_FRAMEWORK`
- `CHAT_ACTIVITY_AGENT_ENABLED`
- `CHAT_QUEST_COACH_AGENT_ENABLED`
- `CHAT_WEEKLY_REVIEW_AGENT_ENABLED`
- `CHAT_SAFETY_AGENT_ENABLED`
- `CHAT_SHOPPING_AGENT_ENABLED`

(근거: `config/settings.py:150`~`config/settings.py:155`)

### 2.2 시각화
```mermaid
flowchart TB
  CS[ChatService] --> HUB[ChatAgentHub]
  HUB --> SG[SafetyGuardAgent]
  HUB --> ACT[ActivityRecommendationAgent]
  HUB --> QC[QuestCoachAgent]
  HUB --> WR[WeeklyReviewAgent]
  HUB --> SHOP[ShoppingAgent]

  SHOP --> IG[intent_gate_tool]
  SHOP --> FC[fashion_catalog_tool]
  SHOP --> RR[rerank_catalog_items_tool]
```

## 3. 데이터 흐름 (/api/chat)
엔드포인트:
- `apps/chat/views.py:17`

주요 흐름:
1. 사용자/상태 준비 (`ensure_profile`, `get_active_state`)
2. 규칙 기반 빠른 응답(인사/정체성)
3. 안전성 검사(Safety agent)
4. 라우팅(Router + Intent Gate + Tool Planner)
5. Tool-calling(action/web/context)
6. 에이전트 숏컷(shopping/activity/weekly/quest_coach)
7. 정책 기반 RAG 조회
8. verifier 기반 진행 상태 업데이트
9. generator로 최종 답변/인용 생성

(근거: `apps/chat/services.py:57`~`apps/chat/services.py:825`)

### 3.1 시각화
```mermaid
sequenceDiagram
  participant U as User
  participant API as ChatAPIView
  participant S as ChatService
  participant QB as QuestBackendService
  participant SA as SafetyGuardAgent
  participant RT as Router/IntentGate/Planner
  participant T as LangChain Tools
  participant A as Agents
  participant R as RAG Retriever
  participant V as QuestVerifier
  participant G as ChatGenerator

  U->>API: POST /api/chat
  API->>S: handle_message()
  S->>QB: ensure_profile/get_active_state
  S->>SA: assess()
  alt blocked
    S-->>API: safety reply
  else pass
    S->>RT: route + policy + plan
    S->>T: optional tool-calling
    S->>A: optional shortcut agent
    S->>R: optional retrieve()
    S->>V: verify/apply progress
    S->>G: generate()
    S-->>API: reply + citations + actions
  end
```

## 4. LangChain을 사용한 이유
LangChain은 이 구조에서 아래 목적에 맞게 사용됩니다.
- Bedrock + tool-calling 루프 표준화
- JSON 응답 추출/복구 공통화
- 런타임 미가용 시 graceful fallback
- Bedrock inference-profile ARN provider 보정

근거:
- `apps/chat/agents/langchain_runtime.py:72` (`invoke_with_tools`)
- `apps/chat/agents/langchain_runtime.py:240` (`_extract_json`)
- `apps/chat/agents/langchain_runtime.py:166`~`apps/chat/agents/langchain_runtime.py:200` (초기화/폴백)
- `apps/chat/agents/langchain_runtime.py:203` (`_resolve_provider`)

## 5. LangChain 사용으로 얻은 이점
- **도구 호출 표준화**: 각 도구를 `@tool`로 선언해 재사용성 확보
- **에이전트별 공통 런타임**: activity/quest/weekly/safety/shopping 모두 동일한 런타임 패턴
- **폴백 내장**: LangChain 미설치 또는 Bedrock init 실패 시 기본 LLM 호출 유지
- **디버깅 용이성**: tool call 로그를 기반으로 품질/오동작 분석 가능

## 6. LangChain 활용을 잘한 부분
- tool-calling 후 결정적 보정 로직 적용
  - 예: category만 나오고 action item 누락 시 deterministic 재실행
  - 근거: `apps/chat/services.py:930`~`apps/chat/services.py:937`
- Intent gate를 도구로 강제 호출하는 오케스트레이션
  - 근거: `apps/chat/services.py:835`~`apps/chat/services.py:869`
- context tool(weather/place/music) 분리 및 선택 호출
  - 근거: `apps/chat/services.py:1017`~`apps/chat/services.py:1076`

## 7. Tool 활용을 잘한 부분
### 7.1 도구 분리
- action: `apps/chat/tools/action.py`
- catalog: `apps/chat/tools/catalog.py`
- web: `apps/chat/tools/web.py`
- context: `apps/chat/tools/context.py`
- fact: `apps/chat/tools/fact.py`
- registry: `apps/chat/tools/registry.py`

### 7.2 품질 보강 포인트
- Tavily 실패 시 DuckDuckGo fallback (`apps/chat/tools/web.py:56`~`apps/chat/tools/web.py:62`)
- 쇼핑 에이전트 live search + rerank + fallback (`apps/chat/agents/shopping_agent.py:106`~`apps/chat/agents/shopping_agent.py:137`)
- 미디어 팩트 가드로 환각 리스크 완화 (`apps/chat/services.py:758`~`apps/chat/services.py:775`)

## 8. RAG 구조
### 8.1 저장 모델
- `documents`, `doc_chunks`, `ingest_jobs` (`apps/docs/models.py`)
- 임베딩 벡터: `VectorField(dimensions=1024)` (`apps/docs/models.py:43`)

### 8.2 Ingest
- S3 다운로드 → 텍스트 추출 → 정규화/chunk → 임베딩 → upsert
- 근거: `apps/rag/ingest.py:24`~`apps/rag/ingest.py:95`

### 8.3 Retrieve
- query embedding + cosine distance 검색
- 다양성 로직(중복/문서 편중 제한)
- inner product retrieval 예시 제공
- 근거: `apps/rag/retriever.py:38`~`apps/rag/retriever.py:75`

### 8.4 시각화
```mermaid
flowchart LR
  S3[S3 문서] --> ING[/POST /api/ingest/]
  ING --> JOB[ingest_jobs]
  ING --> DIS[DocumentIngestService]
  DIS --> EXT[extract/normalize/chunk]
  EXT --> EMB[Bedrock Embedding]
  EMB --> PG[(documents + doc_chunks pgvector)]

  Q[User Query] --> RET[PgVectorRetriever]
  RET --> PG
  RET --> DIV[diversify]
  DIV --> CTX[retriever context]
  CTX --> GEN[ChatGenerator]
  GEN --> OUT[reply + citations]
```

## 9. 현재 구조의 장단점
### 9.1 장점
- 오케스트레이션 파이프라인이 명확함 (`apps/chat/services.py`)
- IntentPolicy로 RAG/Tool 우선순위 선언 가능 (`apps/chat/intent_policy.py`)
- 기능별 에이전트/툴 분리로 확장 용이
- startup bootstrap + advisory lock으로 ingest 안정성 확보 (`apps/rag/bootstrap.py`)
- 테스트 범위가 넓어 회귀 방지에 유리 (`apps/chat/tests/*`)

### 9.2 단점
- `ChatService` 단일 파일 복잡도 높음 (책임 과다)
- Router/IntentGate/ToolPlanner 정책이 분산되어 드리프트 가능성 존재
- 일부 결과 품질이 검색어 생성 품질에 강하게 의존
- observability(도구별 latency/error metric) 체계는 추가 여지 큼

## 10. 결론
현재 `tm-backend` 챗봇은 단순 Q&A를 넘어, **정책 기반 오케스트레이션 + 멀티에이전트 + tool-calling + RAG**를 통합한 실전 구조입니다.

다음 개선 우선순위는 아래가 적절합니다.
1. `ChatService` 책임 분해(도메인 핸들러 단위)
2. Intent 정책 단일화(Router/IntentGate/Planner 규칙 통합)
3. observability 강화(tool call trace, latency, failure reason)
