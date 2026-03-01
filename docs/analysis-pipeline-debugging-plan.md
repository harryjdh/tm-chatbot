---
title: 성향분석 파이프라인 디버깅 계획 (backend + SQS + worker)
---

# 목표
frontend에서 성향분석을 실행했을 때 결과 페이지(`/analysis/result/<id>`)의 `성향/취향/행동코칭`이 비어있는 문제를 **재현 가능하게 만들고**, `enqueue → SQS → worker → Bedrock AgentCore → callback → DB update → frontend 조회`의 어느 구간에서 끊기는지 **job_id(=analysisResultId)** 기준으로 확정한다.

# 핵심 관측 포인트(상관관계 ID)
- 상관관계 ID: `analysisResultId` (backend DB PK, SQS payload에도 포함)
- backend enqueue payload eventType: `analysis.requested.v1`
- worker callback eventType: `analysis.completed.v1`

# 빠른 원인 후보(우선순위)
- **H1. backend가 SQS로 실제 발행하지 않음**
  - `SQS_PUBLISH_ENABLED != 1` 이거나 `SQS_PUBLISH_QUEUE_URL`/`SQS_QUEUE_URL` 모두 누락
  - AWS 자격증명/권한 문제로 `send_message` 실패
- **H2. 발행은 됐는데 worker가 다른 큐를 보고 있음**
  - backend publish 큐(`SQS_PUBLISH_QUEUE_URL`)와 worker consume 큐(`SQS_CONSUME_QUEUE_URL`) 불일치
  - AWS Region/계정 불일치
- **H3. FIFO deduplication 때문에 재시도 enqueue가 무시됨**
  - backend가 `MessageDeduplicationId=analysisResult:<id>:v1`로 고정 → 동일 id 재발행이 5분 간 dedup
- **H4. worker는 처리했지만 callback이 실패(401/네트워크/URL)**
  - `BACKEND_CALLBACK_URL` 오타/접근 불가
  - `BACKEND_CALLBACK_AUTH_HEADER` 불일치로 401
- **H5. callback은 200인데 backend가 결과를 매핑 못함**
  - worker `result.parsed`가 dict가 아니거나, backend가 기대하는 schema(`report_text`, `persona`)가 없음
  - 이 경우 backend는 `llm_status=completed` 이더라도 `llm_error`에 `unmapped agent result: ...`가 남을 수 있음

# 시스템 흐름(코드 기준)
## frontend
- 결과 생성: `POST /api/analysis-results` (`frontend/src/stores/analysisStore.ts:createResultRemote`)
- enqueue: `POST /api/analysis-results/<id>/enqueue` (`frontend/src/services/analysisApi.ts`)
- 결과 조회: `GET /api/analysis-results/<id>` (`frontend/src/stores/analysisStore.ts:fetchResultDetail`)

주의:
- frontend는 enqueue 실패를 **무시**하도록 구현되어 있어(`catch {}`), backend가 `published:false`를 내려도 UI에서는 계속 결과 페이지로 이동할 수 있음.

## backend
- enqueue: `analysis/views.py:AnalysisResultEnqueueView`
  - 조건: `SQS_PUBLISH_ENABLED=1` AND `SQS_PUBLISH_QUEUE_URL` 존재
  - 임시 호환: `SQS_PUBLISH_QUEUE_URL`이 없으면 `SQS_QUEUE_URL` fallback(경고 로그)
  - 발행 payload: `analysis.requested.v1` + `analysisResultId` + `ctx`
  - 발행 후 DB: `llm_status=pending`, `llm_requested_at=now`
- callback: `analysis/views.py:AnalysisResultCallbackView`
  - 기대 eventType: `analysis.completed.v1`
  - `sourceEvent.analysisResultId`로 row 찾아 업데이트

## worker
- consumer: `worker/agentcore_sqs_worker.py`
  - `SQS_CONSUME_QUEUE_URL`에서 long polling
  - 임시 호환: `SQS_CONSUME_QUEUE_URL`이 없으면 `SQS_QUEUE_URL` fallback(경고 로그)
  - `analysisResultId`를 session_id로 사용
  - Bedrock AgentCore 호출 후 `BACKEND_CALLBACK_URL`로 POST
  - 성공 시 `delete_message`

# 디버깅 절차(체크리스트)

## 1) 현재 상태 확인(가장 먼저)
- [ ] backend 환경 변수 확인
  - [ ] `SQS_PUBLISH_ENABLED`가 `1`인가?
  - [ ] `SQS_PUBLISH_QUEUE_URL`이 설정되어 있는가?
  - [ ] fallback 사용 중이면 경고 로그(`falling back to legacy SQS_QUEUE_URL`)가 있는가?
  - [ ] (선택) `BACKEND_CALLBACK_AUTH_HEADER` 설정 값 확인
- [ ] worker 환경 변수 확인
  - [ ] `SQS_CONSUME_QUEUE_URL`이 설정되어 있는가?
  - [ ] fallback 사용 중이면 경고 로그(`falling back to legacy SQS_QUEUE_URL`)가 있는가?
  - [ ] publish/consume 큐 분리 의도가 맞게 반영되었는가?
  - [ ] `BACKEND_CALLBACK_URL`이 실제 접근 가능한 주소인가?
  - [ ] `BACKEND_CALLBACK_AUTH_HEADER`가 backend의 expected와 동일한가?

## 2) 단일 analysisResultId로 end-to-end 추적
1) frontend에서 성향분석 1회 실행하여 `analysisResultId` 확보
2) backend에서 해당 결과 조회
- 기대: 초기에는 summary/성향/취향/코칭이 비어있을 수 있음
3) enqueue 호출 결과 확인
- 기대: `{ published: true, analysisResultId: <id> }`
- 만약 `{ published: false, reason: ... }`면 **H1** 우선 해결
4) SQS 콘솔/지표로 메시지 발행 여부 확인
- 기대: 전송된 메시지 수 증가
5) worker 로그 확인
- 기대 로그:
  - `invoking agentcore: session_id=<id>`
  - `message processed and deleted`
- 로그가 전혀 없다면 **H2** 의심
6) backend callback 로그/DB 확인
- 기대: `AnalysisResult.llm_status == completed`
- 결과 필드가 업데이트 되었는지 확인

## 3) 실패 지점별 조치
### A. enqueue 응답이 published:false
- `SQS_PUBLISH_ENABLED=1` 설정
- `SQS_PUBLISH_QUEUE_URL` 설정 (임시 호환으로 `SQS_QUEUE_URL` 가능)
- backend 실행 환경에 AWS 자격증명이 있는지 확인

### B. published:true인데 SQS에 메시지가 없음
- backend `core/sqs_publisher.py`에서 boto3 `send_message` 예외가 로그로 남는지 확인(현재는 예외를 잡지 않음)
- backend 프로세스 로그에 traceback이 없는지 확인

### C. SQS에 메시지는 있는데 worker가 반응 없음
- worker `SQS_CONSUME_QUEUE_URL` 불일치 여부 확인
- worker IAM 권한 확인(ReceiveMessage/DeleteMessage)
- region/계정 불일치 확인

# dev/prod 점검 절차
## dev
- [ ] backend: `SQS_PUBLISH_ENABLED=1`, `SQS_PUBLISH_QUEUE_URL`이 dev FIFO 큐를 가리키는지 확인
- [ ] worker: `SQS_CONSUME_QUEUE_URL`이 dev FIFO 큐를 가리키는지 확인
- [ ] 두 서비스 로그에서 legacy fallback 경고가 없는지 확인
- [ ] enqueue 1건 후 worker `receive_done -> invoke_done -> callback_done -> delete_done` 흐름 확인

## prod
- [ ] backend: `SQS_PUBLISH_ENABLED=1`, `SQS_PUBLISH_QUEUE_URL`이 prod FIFO 큐를 가리키는지 확인
- [ ] worker: `SQS_CONSUME_QUEUE_URL`이 prod FIFO 큐를 가리키는지 확인
- [ ] prod 배포 후 fallback 경고 로그가 있으면 즉시 env 정리(`SQS_QUEUE_URL` 의존 제거)
- [ ] enqueue/consume 추적 시 `analysisResultId` 기준으로 발행/소비 큐가 동일 환경인지 검증

### D. worker는 처리했는데 callback 실패
- callback 응답 코드 확인(401/404/5xx)
- `BACKEND_CALLBACK_URL`이 컨테이너 기준 주소로 올바른지 확인
  - 예: docker compose면 `http://backend:8000/api/analysis-results/callback` 형태가 필요할 수 있음
- `BACKEND_CALLBACK_AUTH_HEADER` 동일성 확인

### E. callback 200인데 결과가 비어있음
- backend DB의 `llm_error` 확인
  - `unmapped agent result: ...`면 worker가 보내는 `result.parsed` 스키마가 backend 기대와 다름
- worker의 `invoke_agentcore` raw/parsed 응답 확인
  - `parsed`가 null이면 AgentCore가 JSON이 아닌 텍스트를 주는 케이스

# 테스트 방법(권장)
- 가장 단순한 형태로는 `docs/sqs-analysis-e2e-test-plan.md` 절차를 따라가되,
  - 중간중간 `analysisResultId` 기준으로 SQS 메시지/worker 로그/callback을 확인한다.

# 변경/수정 후보(문제 확정 후 적용)
- backend enqueue에서 publish 실패를 로그로 남기기(예외 처리)
- FIFO 재시도 지원(필요 시): 동일 analysisResultId 재-enqueue가 dedup으로 무시되지 않도록 `force` 모드 추가
- worker에 처리/콜백 실패 시 dead-letter 큐(DLQ) 또는 실패 횟수 제한/알람 추가
- frontend에서 enqueue 결과(`published:false`)를 사용자에게 표시하거나 재시도 버튼 제공
