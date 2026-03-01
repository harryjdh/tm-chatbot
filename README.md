# tm-backend

TamaCoach 백엔드(Django) 프로젝트입니다.

이 리포지토리에는 기존 백엔드 API와 함께, 아래 챗봇 기능이 통합되어 있습니다.
- 멀티 에이전트 챗봇 (Activity / Quest Coach / Weekly Review / Safety / Shopping)
- LangChain 기반 tool-calling
- pgvector 기반 RAG (ingest + retrieval + citation)

## 아키텍처 요약
- Framework: Django 5 + DRF
- DB: PostgreSQL + pgvector
- LLM/Embedding: Amazon Bedrock (mock 모드 지원)
- Search Tools: Tavily(기본) + DuckDuckGo fallback
- Quest 연동: 내부(local ORM) 또는 외부 Quest API

핵심 코드 경로:
- `apps/chat/services.py`: 챗봇 오케스트레이션
- `apps/chat/agents/`: 에이전트 허브/개별 에이전트
- `apps/chat/tools/`: action/catalog/web/context/fact tools
- `apps/rag/`: ingest/retriever/bootstrap
- `apps/docs/models.py`: `documents`, `doc_chunks`, `ingest_jobs`

## 주요 API
- `POST /api/chat`
- `GET /api/health`
- `POST /api/ingest`

라우팅 등록:
- `config/urls.py`
- `apps/chat/urls.py`
- `apps/rag/urls.py`

## 로컬 실행

### 1) 사전 준비
- Python 3.11+ 권장
- PostgreSQL (pgvector extension 사용 가능 환경)

### 2) 의존성 설치
```bash
python -m venv .venv
. .venv/Scripts/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -U pip
python -m pip install -r requirements.txt
```

### 3) 환경변수 설정
```bash
cp .env.example .env
```

필수 확인 항목:
- DB
  - `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
- Bedrock
  - `BEDROCK_REGION`
  - `BEDROCK_LLM_MODEL_ID`
  - `BEDROCK_EMBED_MODEL_ID`
  - `MOCK_BEDROCK` (`true/false`)
- Chat/Auth
  - `CHAT_ALLOW_ANONYMOUS` (`0/1`)
- Web Search (Tavily)
  - `CHAT_WEB_SEARCH_ENABLED=1`
  - `CHAT_WEB_SEARCH_PROVIDER=tavily`
  - `CHAT_WEB_SEARCH_TAVILY_API_KEY=<YOUR_KEY>`

주의:
- `.env`의 실제 키/토큰은 커밋 금지
- 운영에서는 Secret Manager/환경변수 주입으로 관리

### 4) DB 마이그레이션
```bash
python manage.py migrate
```

### 5) 서버 실행
```bash
python manage.py runserver
```

헬스체크:
```bash
GET http://127.0.0.1:8000/api/health
```

## pgvector 점검
`pgvector` Python 패키지와 PostgreSQL extension이 모두 필요합니다.

예시(접속 후):
```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

## 챗봇 호출 예시

### 인증 사용(기본)
`CHAT_ALLOW_ANONYMOUS=0`이면 인증 토큰이 필요합니다.

```bash
POST /api/chat
{
  "message": "내 성향 기반 활동 추천해줘"
}
```

### 로컬 테스트용 익명 모드
`CHAT_ALLOW_ANONYMOUS=1`로 설정하면 테스트 시 인증 없이 호출 가능합니다.

```bash
POST /api/chat
{
  "user_id": 1,
  "message": "무신사에서 내 성향에 맞는 옷 추천해줘"
}
```

## RAG ingest

### API ingest
```bash
POST /api/ingest
{
  "s3_uri": "s3://<bucket>/<key>"
}
```

### 시작 시 bootstrap ingest
`.env`에서 아래를 사용하면 서버 시작 시 지정 문서를 bootstrap ingest 합니다.
- `RAG_BOOTSTRAP_ON_STARTUP=true`
- `RAG_BOOTSTRAP_S3_URIS=s3://.../features.md,s3://.../coaching_rules.md,...`
- `RAG_BOOTSTRAP_FORCE_REINGEST=false`

관련 코드:
- `apps/rag/bootstrap.py`
- `apps/rag/apps.py`

## 테스트
챗봇 관련 테스트는 `apps/chat/tests/`에 있습니다.

```bash
python manage.py test
```

필요 시 개별 실행:
```bash
python manage.py test apps.chat.tests.test_action_tools
python manage.py test apps.chat.tests.test_catalog_search
python manage.py test apps.chat.tests.test_web_search
```

## 문서
- 챗봇/에이전트/Tool/RAG 보고서: `docs/CHATBOT_AGENT_TOOL_REPORT_KO.md`
- 챗봇 구성 문서: `docs/chatbot-configuration-ko.md`
- 진행 로그: `docs/CHATBOT_PROGRESS_KO_2026-02-25.md`

## 운영 참고
- Bedrock/Tavily/API 호출 실패 시 폴백 경로가 존재하지만, 운영 품질을 위해 아래 점검 권장
  - Bedrock IAM 권한
  - Tavily API key 유효성
  - DB 연결/pgvector extension
  - Quest API 연결 모드(`QUEST_BACKEND_MODE`)
- `CHAT_ALLOW_ANONYMOUS=1`은 로컬 테스트 전용으로 사용하세요.
