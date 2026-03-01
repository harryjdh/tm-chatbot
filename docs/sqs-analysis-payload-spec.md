# SQS 성향 분석 요청 Payload 명세

이 문서는 백엔드에서 성향 분석(LLM 분석) 요청을 SQS로 enqueue 할 때 사용하는 payload 포맷을 정리한다.

## 1) 자동 재분석(Auto Refresh) Payload

소스:
- `analysis/reanalysis.py`의 `ensure_recent_analysis()`

발동 조건(요약):
- 유저의 최신 `AnalysisResult.created_at`이 `max_age_days`(기본 7일) 이상 경과
- 최근 `max_age_days` 내 `llm_status="pending"` 결과가 없을 것
- `SQS_PUBLISH_ENABLED=1` 및 publish queue URL 설정

### 1.1. Payload 예시(JSON)

```json
{
  "schemaVersion": "1",
  "eventType": "analysis.requested.v1",
  "analysisResultId": 123,
  "userId": 45,
  "sourceType": "auto_refresh",
  "sourceId": 122,
  "requestedAt": "2026-02-25T10:30:00+09:00",
  "ctx": {
    "locale": "ko-KR",
    "profile": {
      "age": 28,
      "gender": "female",
      "mbti": "INFP",
      "hobbies": ["요리", "러닝"],
      "sleep_pattern": "night",
      "exercise": true,
      "pet_type": "cat",
      "weekly_outings": 2
    },
    "features": {
      "sns_stats": {
        "posts": 10,
        "topics_top": ["travel", "food"]
      }
    },
    "egogram": {
      "code": "CP",
      "analysis": "..."
    },
    "behavior": {
      "is_new_user": false,
      "completed_quests": [
        {
          "action": "산책하기",
          "frequency": "daily",
          "completed_at": "2026-02-24"
        }
      ],
      "achievement_rate": 0.7
    },
    "pointers": {
      "file_uris": ["s3://..."],
      "voice_uris": ["s3://..."]
    }
  }
}
```

### 1.2. 필드 정의

| 필드 | 타입 | 필수 | 설명 |
|---|---|---:|---|
| schemaVersion | string | YES | payload 스키마 버전 |
| eventType | string | YES | 이벤트 타입. 현재 `analysis.requested.v1` |
| analysisResultId | number | YES | 새로 생성된 `AnalysisResult.id` |
| userId | number | YES | 유저 ID |
| sourceType | string | YES | 자동 재분석의 경우 `auto_refresh` |
| sourceId | number | YES | 기준이 된(이전) 분석 결과 ID |
| requestedAt | string | YES | 요청 시각(ISO 8601) |
| ctx | object | YES | 분석 컨텍스트. `analysis/ctx_builder.py`의 `build_analysis_ctx()` 결과 |

## 2) 수동 Enqueue(사용자 직접 요청) Payload

소스:
- `analysis/views.py`의 `AnalysisResultEnqueueView`

### 2.1. Payload 예시(JSON)

```json
{
  "schemaVersion": "1",
  "eventType": "analysis.requested.v1",
  "analysisResultId": 123,
  "userId": 45,
  "sourceType": "user",
  "sourceId": null,
  "requestedAt": "2026-02-25T10:31:00+09:00"
}
```

### 2.2. 필드 정의

| 필드 | 타입 | 필수 | 설명 |
|---|---|---:|---|
| schemaVersion | string | YES | payload 스키마 버전 |
| eventType | string | YES | 이벤트 타입. 현재 `analysis.requested.v1` |
| analysisResultId | number | YES | enqueue 대상 `AnalysisResult.id`(기존 레코드) |
| userId | number | YES | 유저 ID |
| sourceType | string | YES | `AnalysisResult.source_type` 값 |
| sourceId | number\|null | YES | `AnalysisResult.source_id` 값 |
| requestedAt | string | YES | 요청 시각(ISO 8601) |

## 3) 자동 vs 수동 차이점

| 구분 | 자동 재분석 | 수동 Enqueue |
|---|---|---|
| ctx 포함 | YES (`ctx` 포함) | NO |
| AnalysisResult 생성 | YES (새 레코드 생성 후 pending) | NO (기존 레코드 pending으로 업데이트) |
| sourceType/sourceId | `auto_refresh` / 이전 분석 id | 기존 레코드 값 사용 |

## 4) 메시지 메타데이터(FIFO)

소스:
- `analysis/reanalysis.py`
- `analysis/views.py`

| 항목 | 값 |
|---|---|
| MessageGroupId | `analysisResult:{analysisResultId}` |
| MessageDeduplicationId | `analysisResult:{analysisResultId}:v1` |
