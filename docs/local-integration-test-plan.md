---
title: Local Backend-Frontend Integration Test Plan
owner: ""
last_updated: 2026-02-12
---

# 목적
로컬 환경에서 **frontend(Vite/Vue)** 와 **backend(Django/DRF)** 를 연결해, OpenAPI 스펙(`openapi.yaml`) 기준으로 기능이 실제로 동작하는지 **단계별로 검증**한다.

# 범위
- **in scope**
  - 로컬에서 FE → BE API 호출 왕복
  - 인증/권한 흐름(가능한 범위에서)
  - DB(PostgreSQL) 기반 CRUD/조회 동작
  - 주요 도메인 API의 정상/에러 케이스
- **out of scope (초기 단계)**
  - 외부 시스템(실 Cognito, 실제 SNS API 등)과의 완전한 E2E
  - 부하/성능 테스트

# 사전 준비(Prerequisites)

## Backend
- **PostgreSQL 준비**
  - 방법 A: `backend/docker-compose.yml` 의 `db` 서비스 사용
  - 방법 B: 로컬에 설치된 PostgreSQL 사용
- 환경변수(없으면 기본값 사용)
  - `DB_NAME` / `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT`
- 마이그레이션
  - `python manage.py migrate`

## Frontend
- `npm install`
- 개발 서버 실행
  - `npm run dev` (기본 포트 5173)

## FE↔BE 연결 방식(택 1)
- 방식 1(권장): **Vite dev server proxy**로 FE는 `/api/...` 로 호출
- 방식 2: FE에서 **절대 Base URL** 사용 (`VITE_API_BASE_URL=http://localhost:8000` 등)

# 테스트 원칙
- **가장 먼저 스모크(최소 성공 경로)** 를 만든다.
- 스모크가 통과하면, 기능 테스트는 **유스케이스 우선순위**로 확대한다.
- 실패 시 아래 순서로 원인 좁히기
  1. 네트워크/프록시/CORS
  2. 인증/권한(401/403)
  3. 입력 검증(400)
  4. 서버 오류(500) → 서버 로그/DB/마이그레이션 확인

# 테스트 단계

## Phase 0. 환경 고정(연동 전 체크)
목표: “페이지가 뜬다”가 아니라 **FE에서 BE API가 실제로 왕복한다**를 확인.

- [x] Backend 서버가 로컬에서 응답한다 (예: `http://localhost:8000`)
- [x] DB 연결 성공 (서버 부팅 시 에러 없음)
- [x] 마이그레이션 완료
- [x] Frontend에서 API 요청이 **정확히 backend로 향한다**
  - DevTools → Network에서 Request URL/Status 확인

결과 기록:
- Backend base URL: http://localhost:8000
- Frontend base/proxy 설정: Vite proxy (/api -> http://localhost:8000)
- DB host/port: localhost:5432

## Phase 1. 스모크 테스트(최소 3개)
목표: 구현 여부를 빠르게 판별하고, 큰 장애물(CORS/인증/DB)을 조기에 제거.

스모크 후보는 아래에서 선택해서 “최소 3개”를 채운다.

### 1) 서버 생존/기본 엔드포인트
- [ ] (예) `GET /health` 또는 가장 단순한 `GET` API
  - 기대: 200
  - 실제: 

### 2) 인증 없이 가능한 API 1개(가능한 경우)
- [x] 엔드포인트: 
  - 기대: 200/204
  - 실제: `GET /api/app-settings/public` -> 200 OK

### 3) 인증 필요한 API 1개
- [x] 엔드포인트: 
  - 기대: 200
  - 실제: `GET /api/home` -> 200 OK
  - 사용한 토큰/자격: `Authorization: Bearer dummy-test@example.com`

추가 스모크(인증 필요):
- `GET /api/quests?date=2026-02-11` -> 200 OK (`Authorization: Bearer dummy-test@example.com`)

로컬 테스트 시 인증 메모:
- 백엔드는 `COGNITO_USE_DUMMY=1` 일 때 더미 인증 모드를 사용한다.
- 더미 모드에서는 `Authorization: Bearer <token>` 의 `<token>` 값이 그대로 `sub` 로 취급된다.
- `<token>` 이 `dummy-<email>` 형태면 email도 함께 세팅된다.

추가로 기록할 것:
- [x] CORS 에러 여부
- [x] 401/403 발생 시 인증 방식 확인 (Bearer JWT? Cognito?)
- [x] 500 발생 시 서버 traceback/로그 링크 또는 요약

## Phase 2. 핵심 기능 테스트(우선순위 5~10개)
목표: 주요 도메인 기능이 “명세대로” 동작하는지 확인.

OpenAPI를 참고해서, 아래 형식으로 우선순위 리스트를 만든다.

템플릿(각 엔드포인트마다 최소 아래 4가지 케이스):
- 정상 케이스 (200/201)
- 입력 오류 (400)
- 권한 오류 (401/403)
- 미존재 리소스 (404) — 해당되는 경우

### 우선순위 목록
- [x] P0-1 엔드포인트: `GET /api/home`
  - 정상:
    - 조건: `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, 홈 화면용 요약 데이터(`user`, `character`, `dailyQuests`, `weeklyQuest`) 반환
    - 실제: 200 OK (FE에서 호출 확인)
  - 400:
    - 조건: (입력 파라미터 없음)
    - 기대: 해당 없음
    - 실제: 해당 없음
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 403 Forbidden (`{"detail":"자격 인증데이터(authentication credentials)가 제공되지 않았습니다."}`)
  - 404:
    - 조건: 해당 없음 (id 기반 리소스 아님)
    - 기대: 해당 없음
    - 실제: 해당 없음

- [x] P0-2 엔드포인트: `GET /api/quests?date={YYYY-MM-DD}`
  - 정상:
    - 조건: 유효한 날짜 또는 date 미지정(오늘 기준), `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, `daily`/`weekly` 퀘스트 목록 반환
    - 실제: 200 OK (`date=2026-02-12`, daily 3개, weekly 1개; 예: `userQuestId` 1~4)
  - 400:
    - 조건: `date=invalid-date` 와 같이 잘못된 형식
    - 기대: 400, validation 오류 응답
    - 실제: 미실행
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 403 Forbidden (인증데이터 없음)
  - 404:
    - 조건: 해당 없음
    - 기대: 해당 없음
    - 실제: 해당 없음

- [x] P0-3 엔드포인트: `PATCH /api/quests/{userQuestId}`
  - 정상:
    - 조건: 실제 존재하는 `userQuestId`, 유효한 `status` 값, `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, 변경된 퀘스트 상태 반환
    - 실제: 200 OK (`PATCH /api/quests/1` + `{"status":"completed"}` -> `{"userQuestId":1,"status":"completed"}`)
  - 400:
    - 조건: body에서 `status` 누락 또는 허용되지 않는 값
    - 기대: 400, validation 오류 응답
    - 실제: 400 Bad Request (`{}` -> `{"status":["이 필드는 필수 항목입니다."]}`)
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 403 Forbidden (인증데이터 없음)
  - 404:
    - 조건: 존재하지 않는 `userQuestId` 로 호출
    - 기대: 404, 리소스 미존재
    - 실제: 404 Not Found (`PATCH /api/quests/999999` -> `{"detail":"Not found"}`)

- [x] P0-4 엔드포인트: `GET /api/mypage`
  - 정상:
    - 조건: `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, `user` + `recentAnalysisResults` 포함한 마이페이지 초기 데이터 반환
    - 실제: 200 OK (`user.id=1,email=test@example.com`, `recentAnalysisResults` 1개)
  - 400:
    - 조건: (입력 파라미터 없음)
    - 기대: 해당 없음
    - 실제: 해당 없음
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 미실행
  - 404:
    - 조건: 해당 없음
    - 기대: 해당 없음
    - 실제: 해당 없음

- [x] P0-5 엔드포인트: `GET /api/psy-test/questions`
  - 정상:
    - 조건: (인증 필요 여부는 구현에 따름, 기본은 로그인 상태에서 확인)
    - 기대: 200, 심리 검사 문항 리스트 반환
    - 실제: 200 OK (시드 후 50개 문항 반환, `id=1..50`, `scaleMin=1`, `scaleMax=5`)
  - 400:
    - 조건: (입력 파라미터 없음)
    - 기대: 해당 없음
    - 실제: 해당 없음
  - 401/403:
    - 조건: 인증 필요한 구현일 경우, Authorization 헤더 없이 호출
    - 기대: 401 또는 403 (구현에 맞게 기록)
    - 실제: 403 Forbidden (인증데이터 없음)
  - 404:
    - 조건: 해당 없음
    - 기대: 해당 없음
    - 실제: 해당 없음

- [x] P0-6 엔드포인트: `POST /api/psy-test/submit`
  - 정상:
    - 조건: 유효한 `answers` 배열(실제 존재하는 questionId, 허용 범위 내 value), 필요 시 `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, `analysisResultId` 와 `redirectPath` 포함 응답
    - 실제: 200 OK (`answers` 3개 제출 -> `analysisResultId=1`, `redirectPath=/analysis-result?resultId=1`)
  - 400:
    - 조건: `answers` 빈 배열, 필수 필드 누락 등 잘못된 요청 바디
    - 기대: 400, validation 오류 응답
    - 실제: 미실행
  - 401/403:
    - 조건: 인증 필요한 구현일 경우, Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 미실행
  - 404:
    - 조건: 잘못된 questionId만 포함된 answers로 제출한 경우 (구현에 따라 400/404 여부 확인)
    - 기대: 400 또는 404 (실제 동작에 맞게 기록)
    - 실제: 미실행

- [x] P0-7 엔드포인트: `GET /api/self-check`
  - 정상:
    - 조건: `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, `user` + `lastSelfCheck` 포함 셀프 체크 초기 데이터 반환
    - 실제: 200 OK (초기: `lastSelfCheck=null`, submit 이후: `lastSelfCheck` 객체 반환)
  - 400:
    - 조건: (입력 파라미터 없음)
    - 기대: 해당 없음
    - 실제: 해당 없음
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 미실행
  - 404:
    - 조건: 해당 없음
    - 기대: 해당 없음
    - 실제: 해당 없음

- [x] P0-8 엔드포인트: `POST /api/self-check/submit`
  - 정상:
    - 조건: 모든 필드에 유효한 값 세팅, `Authorization: Bearer dummy-test@example.com`
    - 기대: 200, `selfCheckId` 및 성공 메시지 반환
    - 실제: 200 OK (`selfCheckId=1`, message=셀프 체크 정보가 저장되었습니다.)
  - 400:
    - 조건: 필수 필드 일부 누락 또는 타입 불일치 등 잘못된 요청 바디
    - 기대: 400, validation 오류 응답
    - 실제: 400 Bad Request (`{"exerciseFlag":"not-a-bool"}` -> `{"exerciseFlag":["Must be a valid boolean."]}`)
  - 401/403:
    - 조건: Authorization 헤더 없이 호출
    - 기대: 401 또는 403
    - 실제: 403 Forbidden (인증데이터 없음)
  - 404:
    - 조건: 해당 없음
    - 기대: 해당 없음
    - 실제: 해당 없음

## Phase 3. 외부 연동/변수 큰 기능(선택)
목표: SNS/Youtube/Cognito 실연동 등 “환경/키”에 의존하는 기능은 마지막에.

- [ ] 엔드포인트: `POST /api/sns/import`
  - 필요한 환경변수/키: SNS 연동용 환경변수 (예: SNS 채널별 OAuth 클라이언트 설정)
  - 모킹 여부(예/아니오): 예 (로컬에서는 실제 외부 OAuth 대신 모킹/더미 엔드포인트 사용 권장)
  - 결과: 

- [ ] 엔드포인트: `POST /api/auth/signup`
  - 필요한 환경변수/키: AWS Cognito 관련 환경변수 (User Pool, Client 등)
  - 모킹 여부(예/아니오): 환경에 따라 결정 (로컬에서는 더미/테스트 User Pool 사용 또는 모킹 고려)
  - 결과: 

- [ ] 엔드포인트: `POST /api/auth/login`
  - 필요한 환경변수/키: AWS Cognito 관련 환경변수 (User Pool, Client 등)
  - 모킹 여부(예/아니오): 환경에 따라 결정 (로컬에서는 더미/테스트 User Pool 사용 또는 모킹 고려)
  - 결과: 

## Phase 4. 최소 자동화(권장)
목표: 한번 통과한 기능이 다시 깨지지 않게 **회귀 방지**.

선택지:
- Postman 컬렉션 → Newman
- Django TestCase/pytest + DRF APIClient

초기 자동화 목표(최소):
- [x] Phase 1 스모크 3개 자동화
  - 대상: `GET /api/app-settings/public`, `GET /api/home`, `GET /api/quests`
  - 방식 예시: Django TestCase + DRF `APIClient` (구현 완료: `core/tests/test_phase4_smoke.py`)

- [x] Phase 2의 P0 중 2~5개 자동화
  - 대상 예시: `PATCH /api/quests/{userQuestId}`, `GET /api/mypage`, `POST /api/psy-test/submit`, `POST /api/self-check/submit`
  - 방식 예시: Django TestCase + DRF `APIClient` (구현 완료: `core/tests/test_phase4_smoke.py`)

실행 방법(로컬/컨테이너):
- `docker compose exec app python manage.py test core.tests.test_phase4_smoke`
- `docker compose exec app python manage.py test core`

실행 결과:
- 총 6 tests, OK

# 버그/이슈 기록 템플릿
아래 템플릿으로 이슈를 남기면 수정 속도가 빨라진다.

- 제목: 
- 재현 단계:
  1) 
  2) 
- 기대 결과: 
- 실제 결과(상태코드/응답/스크린샷): 
- 서버 로그 요약(traceback): 
- DB 상태/마이그레이션 여부: 
- 추정 원인(있으면): 

# 다음 액션
이 문서를 기준으로 진행할 때, 다음 3가지를 먼저 채운다.
- Backend base URL: http://localhost:8000
- 인증 방식(스펙 기준): Cognito JWT (로컬에서는 COGNITO_USE_DUMMY=1 더미 토큰 사용)
- Frontend API 호출 방식(proxy/base url): Vite proxy (/api -> http://localhost:8000)
