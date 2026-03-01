# TamaCoach 챗봇 진행상황 (2026-02-25)

## 1) 기준
- 기준 레포: `tm-backend`
- 기준 일시: 2026-02-25
- 목적: 현재까지 반영된 챗봇 기능/수정사항/검증 내역을 팀 공유용으로 정리

## 2) 핵심 완료 항목

### 2.1 인사/정체성 응답 갱신
- `안녕` 인사 응답을 퀘스트 한정 문구에서 확장형 안내로 변경
  - 성향 기반 활동 추천
  - 콘텐츠 추천(책/게임/패션)
  - 앱 사용 가이드
- `너는 누구야` 정체성 응답도 동일 톤으로 통일

### 2.2 카탈로그(추천) 기능 확장
- 기존 `book/game` 중심 카테고리에 `fashion` 추가
- 패션 질의(옷/패션/코디/무신사/브랜드 등) 시 `CATALOG_SEARCH`로 분기 가능
- 패션 결과는 POC 링크 카드 제공
  - 무신사 검색
  - 29CM 검색
  - 네이버 쇼핑 검색

### 2.3 액션 툴(노래 포함) 상태
- `action_tools.py` 기준 `music_play` 카테고리 이미 활성화 상태
- 노래/음악 요청 시 바로가기 링크 생성 가능
  - YouTube Music
  - Spotify
  - Melon
  - Apple Music

### 2.4 응답 안정화
- 응답 직렬화 시 발생하던 surrogate 인코딩 오류(`UnicodeEncodeError`) 방어 코드 추가
- 응답 정규화 경로에서 invalid surrogate 제거 처리

### 2.5 카테고리별 no-result 응답 보강
- `fashion` no-result 문구 추가
- 게임/도서와 같은 방식으로 재질문 가이드 제공

## 3) 반영 파일
- `apps/chat/services.py`
  - GREETING/IDENTITY 멘트 갱신
  - `fashion` no-result 분기 추가
  - surrogate 제거 방어 로직 추가
- `apps/chat/catalog_search.py`
  - `FASHION_CATEGORY` 추가
  - 패션 키워드 분류 및 패션 검색 링크 카드 추가
  - LangChain tool wrapper(`infer_catalog_category_tool`, `catalog_search_tool`) 호환 유지

## 4) 검증 결과

### 4.1 문법/컴파일
- `python -m py_compile apps/chat/catalog_search.py apps/chat/services.py` 통과

### 4.2 테스트
- `python manage.py test apps.chat.tests.test_catalog_search apps.chat.tests.test_tool_wrappers --verbosity 1`
  - 결과: `Ran 6 tests ... OK`
- `python manage.py test apps.chat.tests.test_action_tools --verbosity 1`
  - 결과: `Ran 17 tests ... OK`

## 5) 운영 확인 체크리스트
- 프론트가 실제로 `tm-backend` API를 바라보는지 확인
  - 브라우저 Network 탭에서 `/api/chat` 요청 host 확인
- 로컬에서 runserver가 여러 개 뜨지 않도록 단일 프로세스로 실행
- 응답이 이전 문구로 보이면 서버 재시작 후 재확인

## 6) 현재 남은 작업(권장)
- `feature/chatbot` 기준 변경 파일 커밋/푸시
- MR 설명에 아래 포함
  - 인사/정체성 멘트 변경
  - 패션 카테고리 추가
  - surrogate 인코딩 방어
  - 테스트 통과 결과

## 7) 추가 반영 (Tavily 웹검색 전환)

### 7.1 적용 목적
- 기존 DuckDuckGo HTML 파싱은 마크업 변경에 취약해 운영 안정성이 낮았음
- 웹검색/팩트조회의 구조화된 JSON 응답이 필요해 Tavily API 경로를 기본으로 추가

### 7.2 코드 반영
- `apps/chat/web_search.py`
  - `CHAT_WEB_SEARCH_PROVIDER` 기반 provider 분기 추가
  - `tavily` 경로 추가:
    - `CHAT_WEB_SEARCH_TAVILY_API_URL`
    - `CHAT_WEB_SEARCH_TAVILY_API_KEY`
    - `CHAT_WEB_SEARCH_TAVILY_SEARCH_DEPTH`
    - `CHAT_WEB_SEARCH_TAVILY_TOPIC`
    - `CHAT_WEB_SEARCH_TAVILY_INCLUDE_ANSWER`
  - Tavily 실패/키 누락 시 DuckDuckGo fallback 유지
- `apps/chat/fact_search.py`
  - `CHAT_FACT_SEARCH_PROVIDER` 추가
  - `tavily` 설정 시 웹검색 우선 조회
  - 결과 없으면 기존 Wikipedia 조회로 fallback
- `config/settings.py`
  - `CHAT_FACT_SEARCH_PROVIDER` 설정 추가
  - `CHAT_WEB_SEARCH_PROVIDER` 기본값을 `tavily`로 조정
- `.env.example`
  - Tavily 관련 환경변수 샘플 추가

### 7.3 테스트 반영
- `apps/chat/tests/test_web_search.py`
  - Tavily 결과 정규화
  - include_domains payload 반영 여부
  - Tavily 키 미설정 시 fallback 경로
- `apps/chat/tests/test_fact_search.py` (신규)
  - Tavily 우선 조회
  - Tavily 결과 없음 시 Wikipedia fallback

### 7.4 검증 결과
- 실행: `python manage.py test apps.chat.tests.test_web_search apps.chat.tests.test_fact_search --verbosity 1`
- 결과: `Ran 7 tests ... OK`

### 7.5 운영 설정 체크
- 필수:
  - `CHAT_WEB_SEARCH_ENABLED=1`
  - `CHAT_WEB_SEARCH_PROVIDER=tavily`
  - `CHAT_WEB_SEARCH_TAVILY_API_KEY=<SECRET>`
- 권장:
  - `CHAT_FACT_SEARCH_PROVIDER=tavily`
  - `CHAT_WEB_SEARCH_ALLOWED_DOMAINS`로 도메인 제한
