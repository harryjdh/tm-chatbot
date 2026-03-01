# 통합 테스트 중 이슈/주의사항 메모 (FE 버전 교체 대비)

이 문서는 로컬 환경에서 FE↔BE 통합 테스트를 진행하면서 실제로 겪었던 시행착오(헤더, 파라미터, Swagger 사용법, 시드 데이터 등)를 정리한 메모이다.

## 1) 인증 헤더 관련 (가장 빈번)

### 1-1. 더미 인증 모드 동작
- 백엔드에서 `COGNITO_USE_DUMMY=1`인 경우, `Authorization: Bearer <token>`의 `<token>` 값이 그대로 `sub`로 취급된다.
- FE/수동 테스트에서 사용한 토큰 예시:
  - `Authorization: Bearer dummy-test@example.com`

### 1-2. Authorization 누락 시 403
- 다수 API에서 Authorization 헤더가 없으면 아래 형태로 `403 Forbidden`이 반환된다.
  - 예: `{"detail":"자격 인증데이터(authentication credentials)가 제공되지 않았습니다."}`

### 1-3. Swagger UI의 "Bearer Bearer ..." 이슈
- Swagger UI에서 `Authorize` 입력값에 `Bearer ...`까지 넣으면,
  - 실제 요청 헤더가 `Authorization: Bearer Bearer <token>` 형태로 나갈 수 있다.
- 권장:
  - Swagger `Authorize` 입력에는 **토큰만** 입력한다.
  - 예: `dummy-test@example.com`

## 2) 상태코드 확인 팁

- curl로 상태코드를 확실히 보려면 `-i` 옵션을 사용한다.
  - 예: `curl -i -X GET http://localhost:8000/api/home -H "Authorization: Bearer dummy-test@example.com"`

## 3) 파라미터/포맷 관련

### 3-1. 날짜 파라미터
- `/api/quests` 및 `/api/quest-history`는 `date=YYYY-MM-DD` 형태를 사용한다.
- `quest-history`는 `date` 파라미터가 없으면 `400`을 반환한다.

## 4) 데이터가 비어 보이는 문제(시드 필요)

### 4-1. 퀘스트가 빈 배열로 오는 경우
- `GET /api/quests` 응답이 `{"daily":[],"weekly":[]}`로 비어 있을 수 있다.
- 원인: 해당 유저에 대한 `UserQuest`가 생성(할당)되지 않은 상태.
- 해결: 시드 커맨드로 템플릿 및 당일 퀘스트 생성
  - 컨테이너에서 실행 예시:
    - `docker compose exec app python manage.py seed_quests --email test@example.com`
  - 주의: 토큰이 `dummy-test@example.com`이면, 실제 유저 sub는 `dummy-test@example.com`이므로 이메일을 맞춰서 실행해야 한다.

### 4-2. 심리검사 문항이 빈 배열로 오는 경우
- `GET /api/psy-test/questions`가 `[]`로 내려오면 문항 데이터가 없는 상태다.
- 해결:
  - `docker compose exec app python manage.py seed_psy_questions`

## 5) 대표적인 400 케이스 생성 방법

- `/api/quests/{userQuestId}` PATCH
  - `{}`로 보내면 `status` 필수 validation으로 400이 발생한다.
- `/api/self-check/submit`
  - 필드 대부분이 optional이라 누락만으로는 400이 안 날 수 있다.
  - 대신 타입 불일치를 이용한다.
    - 예: `{"exerciseFlag":"not-a-bool"}` -> `400 Bad Request`

## 6) 자동화(Phase 4) 관련

- Django TestCase + DRF `APIClient` 기반 스모크 테스트를 추가했다.
  - 파일: `core/tests/test_phase4_smoke.py`
- 실행:
  - `docker compose exec app python manage.py test core.tests.test_phase4_smoke`
  - `docker compose exec app python manage.py test core`
