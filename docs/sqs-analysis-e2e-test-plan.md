---
title: SQS 기반 성향분석 End-to-End 테스트 계획
---

# 목적
backend가 SQS FIFO 큐에 성향분석 요청(`analysis.requested.v1`)을 발행하고, worker가 이를 소비하여 Bedrock AgentCore를 호출한 뒤, 결과를 backend callback(`analysis.completed.v1`)으로 전달하여 DB에 저장되는 전체 흐름을 검증한다.

# 범위 (포함/제외)
## 포함
- Frontend에서 수집된 YouTube 프로필 데이터가 backend에 저장되는지 확인
- backend에서 enqueue 수행 시 SQS 메시지가 정상 발행되는지 확인
- worker가 SQS 메시지를 폴링하여 AgentCore를 호출하는지 확인
- worker callback을 backend가 수신/검증하고 AnalysisResult를 업데이트하는지 확인

## 제외
- Cognito 실토큰 연동/검증(이 문서는 더미/임시 인증으로 파이프라인 검증이 목적)
- 프론트 UI 품질/UX

# 사전 조건
- AWS SQS FIFO 큐가 생성되어 있고 URL을 알고 있어야 함
- Bedrock AgentCore ARN 및 실행 권한이 준비되어 있어야 함
- backend/worker가 동일 AWS 계정 또는 접근 가능한 네트워크에서 실행되어야 함

# 환경 변수
## backend
- `SQS_PUBLISH_ENABLED=1`
- `SQS_PUBLISH_QUEUE_URL=<https://sqs....amazonaws.com/.../tama-dev.fifo>`
- (임시 호환) `SQS_QUEUE_URL=<legacy fallback queue url>`
- `AWS_REGION=ap-northeast-2` (필요 시)
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (로컬에서 실행 시)

Callback 인증(내부 시크릿 방식 권장):
- `BACKEND_CALLBACK_AUTH_HEADER=X-Internal-Token: <shared-secret>`
  - worker가 callback을 호출할 때 동일 헤더를 추가해야 함

로컬 더미 인증(선택):
- `COGNITO_USE_DUMMY=1`
  - 이 경우 Authorization을 `Bearer dummy-test@example.com` 형태로 테스트할 수 있음

## worker
- `SQS_CONSUME_QUEUE_URL=<https://sqs....amazonaws.com/.../tama-dev.fifo>`
- (임시 호환) `SQS_QUEUE_URL=<legacy fallback queue url>`
- `BEDROCK_AGENTCORE_ARN=<agentcore arn>`
- `BACKEND_CALLBACK_URL=http://<backend-host>/api/analysis-results/callback`
- `BACKEND_CALLBACK_AUTH_HEADER=X-Internal-Token: <shared-secret>`
- `AWS_REGION=ap-northeast-2` (필요 시)
- `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (로컬에서 실행 시)

# 테스트 데이터
- 최소 1명의 사용자 계정(더미 인증/실 계정 중 택1)
- AnalysisResult 레코드 1건 (또는 심리테스트 제출로 생성)
- (선택) YouTube profile sync payload 1건

# 테스트 절차

## 0) DB 마이그레이션 적용(backend)
- `sns_integration` 앱에 `YoutubeProfileSnapshot`이 생성되어 있어야 함

검증:
- 테이블 생성 확인(관리자/DB 도구)

## 1) YouTube 프로필 동기화 저장 확인(backend)
### 방법 A: 프론트 화면에서 실행
- `AnalysisYoutubeView` 화면에서 “가져오기” 실행
- backend로 `/api/youtube/profile` POST가 발생

### 방법 B: curl로 직접 호출
- 요청 URL: `POST /api/youtube/profile`

예시(더미 인증):
```bash
curl -X POST "http://localhost:8000/api/youtube/profile" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer dummy-test@example.com" \
  -d '{
    "provider": "youtube",
    "synced_at": "2026-02-19T00:00:00Z",
    "profile": {"subscriptions": [], "channels": [], "playlists": [], "playlist_items": [], "videos": []}
  }'
```

검증:
- 응답 `{ ok: true, id: <snapshot_id> }`
- DB에 `YoutubeProfileSnapshot` row 1건 생성

## 2) AnalysisResult 생성
### 방법 A: 기존 API/화면 흐름 사용
- 심리테스트 제출 등으로 AnalysisResult 생성

### 방법 B: 이미 생성된 AnalysisResult 사용
- `analysis_result_id`를 확보

검증:
- `GET /api/analysis-results/<id>`가 200

## 3) enqueue 수행(backed -> SQS)
- 엔드포인트: `POST /api/analysis-results/<id>/enqueue`

예시(더미 인증):
```bash
curl -X POST "http://localhost:8000/api/analysis-results/123/enqueue" \
  -H "Authorization: Bearer dummy-test@example.com"
```

검증:
- 응답 200
- `analysis_result.llm_status == "pending"`
- SQS에 `analysis.requested.v1` 메시지가 들어감
  - (선택) AWS 콘솔에서 메시지 확인

추가 검증(중요):
- 발행된 메시지 body에 `ctx`가 포함되어야 함
- `ctx.features.sns_stats`가 존재하면 YouTube snapshot 반영이 된 것

## 4) worker 폴링 및 AgentCore 호출
- worker 실행 후 로그 확인

검증:
- worker가 메시지를 수신(analysisResultId 확인)
- AgentCore 호출 성공(혹은 실패 시 에러 로그)

## 5) callback 수신 및 DB 저장(worker -> backend)
- worker가 backend에 callback 호출
- backend가 callback payload를 파싱하여 AnalysisResult 업데이트

검증:
- callback 응답이 2xx
- `analysis_result.llm_status == "completed"`
- 최소 필드 업데이트:
  - `summary`
  - `tendency_personality`
  - `preference_likes`
  - `coaching_tips`
- 실패 케이스일 경우:
  - `analysis_result.llm_status == "failed"` (구현에 따라 다를 수 있음)
  - `analysis_result.llm_error`에 원인 저장

# 결과 검증(최종)
- `GET /api/analysis-results/<id>`
  - `summary`가 비어있지 않음
  - `tendency.personality`가 비어있지 않음
  - `preference.likes`가 비어있지 않음
  - `coaching.tips`가 비어있지 않음

# 장애/트러블슈팅
## SQS에 메시지가 안 들어감
- backend의 `SQS_PUBLISH_ENABLED`, `SQS_PUBLISH_QUEUE_URL` 확인
- fallback 사용 시 backend 로그에 `falling back to legacy SQS_QUEUE_URL` 경고가 있는지 확인
- backend 실행 환경의 AWS 자격증명/권한 확인

## worker가 메시지를 못 받음
- worker의 `SQS_CONSUME_QUEUE_URL`이 정확한지 확인
- fallback 사용 시 worker 로그에 `falling back to legacy SQS_QUEUE_URL` 경고가 있는지 확인
- worker AWS 권한(ReceiveMessage/DeleteMessage) 확인
- FIFO queue의 group/dedup 설정 확인

# dev/prod 점검 체크리스트
## dev
- [ ] backend `SQS_PUBLISH_QUEUE_URL`이 dev 큐
- [ ] worker `SQS_CONSUME_QUEUE_URL`이 dev 큐
- [ ] fallback 경고 로그 없음
- [ ] enqueue 1건에서 publish/consume/callback/delete까지 완료

## prod
- [ ] backend `SQS_PUBLISH_QUEUE_URL`이 prod 큐
- [ ] worker `SQS_CONSUME_QUEUE_URL`이 prod 큐
- [ ] fallback 경고 로그 없음
- [ ] 분석 결과 1건 기준 end-to-end 성공 및 재처리 메시지 적체 없음

## callback이 401/403
- backend의 `BACKEND_CALLBACK_AUTH_HEADER`와 worker의 값이 동일한지 확인
- callback URL이 올바른지 확인

## callback이 200인데 DB가 업데이트 안 됨
- backend callback view가 기대하는 payload schema(event type, fields) 확인
- worker가 보내는 `analysis.completed.v1` payload 로그 확인

# 다음 단계(Cognito 연동)
이 문서의 end-to-end 테스트가 통과하면,
- 프론트 `Authorization: Bearer <cognito_access_token>`로 실제 JWT가 전달되도록 변경/검증
- backend `CognitoJWTAuthentication`이 JWKS/issuer/audience 등을 기준으로 검증하도록 환경값 점검

