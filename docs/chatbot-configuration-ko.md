# TamaCoach Chatbot Configuration (tm-backend 기준)

## 1. 범위
- 이 문서는 `C:\Users\DS27\Desktop\tm-backend`의 현재 구현 기준 챗봇 구성을 정리한다.
- 대상 기능: `챗 API`, `에이전트`, `툴`, `RAG`, `퀘스트 백엔드 연동`, `운영/트러블슈팅`.

## 2. 엔드포인트
- `POST /api/chat` (`apps/chat/views.py`)
- `GET /api/health` (`apps/chat/views.py`)
- `POST /api/ingest` (`apps/rag/views.py`)

보조 헬스체크:
- `GET /health` (`config/urls.py`의 core health)

## 3. 챗 처리 파이프라인
핵심 진입점은 `apps/chat/services.py`의 `ChatService.handle_message()`다.

처리 순서:
1. 사용자 프로필 보장 및 이벤트 정리(`quest_service.ensure_profile`, `prune_old_events`)
2. 인사/정체성 질의 규칙 응답
3. 안전성 검사(`SafetyGuardAgent`)
4. 라우팅(`ChatRouter.route`)
5. 개인화/주간리뷰/퀘스트코치 에이전트 우선 실행
6. 툴 컨텍스트 생성(카탈로그/액션 링크)
7. 필요 시 RAG 검색(`PgVectorRetriever`)
8. 진행 검증 및 상태 업데이트(`QuestVerifier`, `QuestBackendService.apply_verification`)
9. 생성(`ChatGenerator`)
10. 미디어 팩트 가드 적용(근거 없는 작품 정보 차단 후 외부 팩트 조회)
11. 이벤트 기록 후 응답 반환

응답 특징:
- `reply`는 Markdown 형태를 의도
- `actions`(링크 목록) 포함 가능
- `citations`는 최종 응답에서 빈 배열로 정규화 처리됨

## 4. 라우팅 인텐트
`apps/chat/router.py`

지원 인텐트:
- `GET_TODAY_QUEST`
- `REPORT_PROGRESS`
- `ASK_HELP`
- `APP_GENERAL`
- `OFF_TOPIC`
- `CHANGE_DIFFICULTY`
- `REGEN_QUEST`
- `CATALOG_SEARCH`
- `ACTIVITY_RECOMMENDATION`

룰 기반 선처리 후, 애매한 경우 LLM 라우팅 프롬프트로 보완한다.

## 5. 에이전트 구성
`apps/chat/agents/agent_hub.py`

활성 에이전트:
- `ActivityRecommendationAgent`: 성향 기반 활동 추천 (3~5개)
- `QuestCoachAgent`: 현재 step 기준 다음 행동/체크리스트 제안
- `WeeklyReviewAgent`: 최근 7일 요약과 다음 주 집중 포인트 제안
- `SafetyGuardAgent`: 위험 발화 차단

LangChain 연동:
- 래퍼: `apps/chat/agents/langchain_runtime.py`
- 사용 가능 시 LangChain Bedrock 호출
- 실패/미설치 시 기존 `llm_client.generate_json()` 경로로 자동 폴백

## 6. 툴 구성
### 6.1 Action Tools
`apps/chat/action_tools.py`

카테고리:
- `movie_booking`
- `book_purchase`
- `game_install`

기능:
- 사용자 메시지에서 액션 카테고리 판별
- 카테고리별 링크 아이템 생성
  - 영화: 상영/예매 링크 + OTT 검색 링크
  - 도서: 교보문고/알라딘 검색 링크
  - 게임: Steam/Play Store 링크

LangChain tool 데코레이터:
- `@tool("detect_action_category_tool")`
- `@tool("build_action_items_tool")`

실행 방식:
- `apps/chat/services.py`에서 LangChain runtime(`LangChainBedrockJSONInvoker.invoke_with_tools`)으로
  실제 tool-calling 루프를 실행한다.
- 모델이 `detect_action_category_tool` -> `build_action_items_tool` 순서로 호출하도록 유도한다.
- tool-calling 실패 시 기존 규칙 기반(`detect_action_category`, `build_action_items`)으로 폴백한다.

### 6.2 Catalog Search
`apps/chat/catalog_search.py`

외부 검색:
- 도서: Google Books API
- 게임: Steam Store Search API

폴백:
- API 결과가 없으면 내부 fallback catalog 반환

### 6.3 Media Fact Guard
`apps/chat/fact_search.py` + `apps/chat/services.py`

역할:
- 작품 줄거리/원작 등 사실 질의에서 근거 부족 할루시네이션 방지
- `CHAT_FACT_SEARCH_PROVIDER=tavily`일 때 Tavily 웹검색 결과 우선 사용
- Tavily 결과가 없으면 Wikipedia(ko/en) 조회로 fallback
- 없으면 단정 대신 검증 불가 안내

## 7. RAG 구성
데이터 모델(`apps/docs/models.py`):
- `documents`
- `doc_chunks` (pgvector `VectorField(1024)`)
- `ingest_jobs`

Ingest 파이프라인:
- 입력: `POST /api/ingest` (`s3_uri` 또는 `bucket+key`)
- 처리: S3 다운로드 -> 텍스트 추출 -> 정규화 -> chunking -> embedding -> upsert
- 구현: `apps/rag/ingest.py`

Retriever:
- 구현: `apps/rag/retriever.py`
- 기본: cosine distance top-k + 다양성/중복 억제
- 보조: inner product 예시 메서드 제공

Bootstrap ingest:
- 실행 함수: `apps/rag/bootstrap.py`
- 커맨드: `python manage.py bootstrap_rag_docs [--force]`
- 환경변수: `RAG_BOOTSTRAP_ON_STARTUP`, `RAG_BOOTSTRAP_S3_URIS` 등

## 8. 퀘스트 백엔드 연동
`apps/chat/quest_backend.py`

모드:
- `QUEST_BACKEND_MODE=local`
  - 로컬 DB(`quests.UserQuest`)에서 active state 조회/업데이트
- `QUEST_BACKEND_MODE=api`
  - 외부 퀘스트 API 호출(`QUEST_API_*` 경로 사용)

## 9. 인증/권한
- 기본: `IsAuthenticated` (`apps/chat/views.py`)
- 예외: `CHAT_ALLOW_ANONYMOUS=1`이면 `/api/chat` 익명 허용
- 주의: 익명 허용은 로컬 테스트 전용으로 사용 권장

## 10. 주요 환경변수
`config/settings.py`, `.env.example`

Bedrock:
- `BEDROCK_REGION`
- `BEDROCK_LLM_MODEL_ID`
- `BEDROCK_LLM_PROVIDER`
- `BEDROCK_EMBED_MODEL_ID`
- `MOCK_BEDROCK`

Chat:
- `CHAT_ALLOW_ANONYMOUS`
- `CHAT_AGENT_FRAMEWORK` (`langchain` 권장)
- `CHAT_ACTIVITY_AGENT_ENABLED`
- `CHAT_QUEST_COACH_AGENT_ENABLED`
- `CHAT_WEEKLY_REVIEW_AGENT_ENABLED`
- `CHAT_SAFETY_AGENT_ENABLED`
- `CHAT_FACT_SEARCH_ENABLED`
- `CHAT_FACT_SEARCH_PROVIDER` (`tavily` 또는 `wikipedia`)
- `CHAT_FACT_SEARCH_TIMEOUT_SEC`
- `CHAT_WEB_SEARCH_ENABLED`
- `CHAT_WEB_SEARCH_PROVIDER` (`tavily` 권장, 실패 시 duckduckgo fallback)
- `CHAT_WEB_SEARCH_TAVILY_API_KEY`
- `CHAT_WEB_SEARCH_TAVILY_API_URL`
- `CHAT_WEB_SEARCH_TAVILY_SEARCH_DEPTH`
- `CHAT_WEB_SEARCH_TAVILY_TOPIC`
- `CHAT_WEB_SEARCH_ALLOWED_DOMAINS`

Quest backend:
- `QUEST_BACKEND_MODE`
- `QUEST_API_BASE_URL`
- `QUEST_API_BEARER_TOKEN`
- `QUEST_API_*_PATH`

RAG:
- `RAG_EMBEDDING_DIM`
- `RAG_TOP_K`
- `RAG_FETCH_K`
- `RAG_BOOTSTRAP_ON_STARTUP`
- `RAG_BOOTSTRAP_FORCE_REINGEST`
- `RAG_BOOTSTRAP_S3_URIS`
- `ASYNC_INGEST`
- `USE_CELERY`
- `S3_DOCUMENT_BUCKET`

## 11. 테스트
에이전트/툴/검색 가드 테스트:
- `python manage.py test apps.chat.tests.test_action_tools -v 1`
- `python manage.py test apps.chat.tests.test_activity_agent -v 1`
- `python manage.py test apps.chat.tests.test_quest_coach_agent -v 1`
- `python manage.py test apps.chat.tests.test_weekly_review_agent -v 1`
- `python manage.py test apps.chat.tests.test_safety_guard_agent -v 1`
- `python manage.py test apps.chat.tests.test_catalog_search -v 1`
- `python manage.py test apps.chat.tests.test_media_fact_guard -v 1`

## 12. 운영 체크리스트
1. `python manage.py migrate` 완료
2. `vector` extension 활성 상태 확인
3. Bedrock/S3 권한(실행 role) 확인
4. `RAG_BOOTSTRAP_S3_URIS` 또는 `/api/ingest`로 문서 반영
5. `/api/health` 200 확인
6. 인증 정책(`CHAT_ALLOW_ANONYMOUS`) 운영값 재확인

## 13. 주요 트러블슈팅
### 13.1 `/api/chat` 401/403
- 인증 토큰 누락 또는 user_id mismatch
- `CHAT_ALLOW_ANONYMOUS` 값 확인(로컬 테스트 한정)

### 13.2 Ingest 실패: `NoCredentialsError`
- 런타임 IAM role 또는 AWS credentials 미설정
- S3 bucket/key 권한 점검 필요

### 13.3 Bedrock 호출 실패
- `BEDROCK_REGION`, `BEDROCK_LLM_MODEL_ID`, `BEDROCK_LLM_PROVIDER` 불일치
- Inference profile ARN 사용 시 provider 지정 필요

### 13.4 pgvector 관련 오류
- DB에 `vector` extension 미설치/비호환
- 마이그레이션 및 확장 설치 상태 확인

### 13.5 모델 출력이 JSON 포맷 불량
- 런타임에서 JSON 추출/정규화 폴백 경로 존재
- 반복 시 프롬프트/모델 설정(Bedrock 모델, max_tokens) 점검
