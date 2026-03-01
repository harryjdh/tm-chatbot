# DB 테이블 명세 (Django Models 기준)

이 문서는 현재 프로젝트의 Django 모델 정의를 기준으로 작성한 DB 테이블 명세이다.

- 기본 규칙
  - 별도 `Meta.db_table` 지정이 없으므로, 실제 테이블명은 기본적으로 `앱명_모델명(소문자)` 형태가 된다.
    - 예: `accounts_user`, `analysis_analysisresult`
  - 단, 일부 앱(예: `docs`)은 `Meta.db_table`로 테이블명을 직접 지정한다.
  - 모든 모델은 Django 기본 PK인 `id`(BigAutoField/AutoField; DB에서는 대개 `bigint` 또는 `integer`)를 가진다.
  - 정확한 DB 컬럼 타입은 DB엔진(PostgreSQL) 및 마이그레이션 설정에 의해 결정된다. 여기서는 Django 필드 타입과 제약을 중심으로 정리한다.

## 1) accounts

### 1.1. `accounts_user` (User)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| email | EmailField | NO | UNIQUE |
| name | CharField(100) | NO |  |
| age | IntegerField | YES | blank 허용 |
| gender | CharField(20) | YES | blank 허용 |
| cognito_sub | CharField(64) | NO | UNIQUE, (더미 인증 시 `sub`로 사용) |
| last_login_at | DateTimeField | YES | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

 참조 관계:
 - (참조됨)
   - `analysis_analysisresult.user -> accounts_user.id`
   - `psy_psytestsession.user -> accounts_user.id`
   - `psy_psyanswer.user -> accounts_user.id`
   - `selfcheck_selfcheckentry.user -> accounts_user.id`
   - `quests_userquest.user -> accounts_user.id`
   - `sns_integration_usersnsaccount.user -> accounts_user.id`
   - `sns_integration_youtubeprofilesnapshot.user -> accounts_user.id`
   - `sns_integration_youtubeoauthstate.user -> accounts_user.id`
   - `sns_integration_youtubeoauthtoken.user -> accounts_user.id`

## 2) analysis

### 2.1. `analysis_analysisresult` (AnalysisResult)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| character_name | CharField(100) | NO |  |
| character_image_url | CharField(255) | NO | blank 허용 |
| summary | TextField | NO | blank 허용 |
| tendency_personality | TextField | NO | blank 허용 |
| tendency_behavior_pattern | TextField | NO | blank 허용 |
| preference_likes | TextField | NO | blank 허용 |
| preference_dislikes | TextField | NO | blank 허용 |
| coaching_tips | TextField | NO | blank 허용 |
| agent_raw | TextField | NO | blank 허용, default="" |
| agent_parsed | JSONField | YES | blank 허용 |
| agent_response_keys | JSONField | YES | blank 허용 |
| llm_status | CharField(20) | NO | default=`pending` |
| llm_requested_at | DateTimeField | YES | blank 허용 |
| llm_error | TextField | NO | blank 허용 |
| source_type | CharField(50) | YES | blank 허용 |
| source_id | BigIntegerField | YES | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

### 2.2. `analysis_egogramtype` (EgogramType)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| code | CharField(20) | NO | UNIQUE (예: 에고그램 타입 코드) |
| interpretation | TextField | NO |  |
| created_at | DateTimeField(auto_now_add) | NO |  |

## 3) psy

### 3.1. `psy_psyquestion` (PsyQuestion)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| code | CharField(50) | YES | blank 허용 (스코어링 dimension 추출에 사용될 수 있음) |
| text | TextField | NO | 문항 텍스트 |
| order_index | IntegerField | NO | 정렬 기준 |
| scale_min | IntegerField | NO | default=1 |
| scale_max | IntegerField | NO | default=5 |
| reverse_scored | BooleanField | NO | default=False |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

### 3.2. `psy_psytestsession` (PsyTestSession)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| status | CharField(20) | NO | default=`in_progress` |
| created_at | DateTimeField(auto_now_add) | NO |  |
| completed_at | DateTimeField | YES | blank 허용 |

### 3.3. `psy_psyanswer` (PsyAnswer)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| session_id | ForeignKey(PsyTestSession) | YES | FK -> `psy_psytestsession.id`, on_delete=SET_NULL |
| question_id | ForeignKey(PsyQuestion) | NO | FK -> `psy_psyquestion.id`, on_delete=CASCADE |
| answer_value | IntegerField | NO |  |
| created_at | DateTimeField(auto_now_add) | NO |  |

## 4) selfcheck

### 4.1. `selfcheck_selfcheckentry` (SelfCheckEntry)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| hobby | TextField | NO | blank 허용 |
| sleep_pattern | CharField(50) | NO | blank 허용 |
| exercise_flag | BooleanField | NO | default=False |
| exercise_per_week | IntegerField | YES | blank 허용 |
| exercise_type | CharField(20) | NO | blank 허용 |
| pet_type | CharField(100) | NO | blank 허용 |
| mbti | CharField(4) | NO | blank 허용 |
| outing_per_week | IntegerField | YES | blank 허용 |
| speech_audio_path | CharField(255) | YES | blank 허용 |
| self_intro_doc_path | CharField(255) | YES | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |

## 5) quests

### 5.1. `quests_questtemplate` (QuestTemplate)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| title | CharField(200) | NO |  |
| description | TextField | NO | blank 허용 |
| type | CharField(20) | NO | 예: `daily`, `weekly` |
| is_active | BooleanField | NO | default=True |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

### 5.2. `quests_userquest` (UserQuest)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| quest_template_id | ForeignKey(QuestTemplate) | NO | FK -> `quests_questtemplate.id`, on_delete=CASCADE |
| status | CharField(20) | NO | default=`pending` |
| period_date | DateField | YES | 일일 퀘스트 날짜 |
| week_start_date | DateField | YES | 주간 퀘스트 기준 주 시작일 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| completed_at | DateTimeField | YES | blank 허용 |

## 6) sns_integration

### 6.1. `sns_integration_snschannel` (SnsChannel)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| code | CharField(50) | NO | UNIQUE |
| name | CharField(100) | NO |  |
| icon_url | CharField(255) | YES | blank 허용 |
| is_active | BooleanField | NO | default=True |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

### 6.2. `sns_integration_usersnsaccount` (UserSnsAccount)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| sns_channel_id | ForeignKey(SnsChannel) | NO | FK -> `sns_integration_snschannel.id`, on_delete=CASCADE |
| external_user_id | CharField(255) | NO | 외부 플랫폼 유저 식별자 |
| display_name | CharField(255) | YES | blank 허용 |
| access_token | TextField | YES | blank 허용 |
| refresh_token | TextField | YES | blank 허용 |
| status | CharField(20) | NO | default=`connected` |
| connected_at | DateTimeField(auto_now_add) | NO |  |
| disconnected_at | DateTimeField | YES | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

### 6.3. `sns_integration_youtubeprofilesnapshot` (YoutubeProfileSnapshot)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| provider | CharField(50) | NO | default=`youtube` |
| synced_at | DateTimeField | NO |  |
| profile | JSONField | NO | default=dict |
| created_at | DateTimeField(auto_now_add) | NO |  |

### 6.4. `sns_integration_youtubeoauthstate` (YoutubeOAuthState)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | ForeignKey(User) | NO | FK -> `accounts_user.id`, on_delete=CASCADE |
| state | CharField(128) | NO | UNIQUE |
| code_verifier | TextField | NO |  |
| created_at | DateTimeField(auto_now_add) | NO |  |

### 6.5. `sns_integration_youtubeoauthtoken` (YoutubeOAuthToken)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| user_id | OneToOneField(User) | NO | UNIQUE, FK -> `accounts_user.id`, on_delete=CASCADE |
| access_token | TextField | NO |  |
| refresh_token | TextField | YES | blank 허용 |
| scope | TextField | YES | blank 허용 |
| token_type | CharField(50) | YES | blank 허용 |
| expires_at | DateTimeField | YES | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

## 7) docs

### 7.1. `documents` (Document)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| s3_uri | CharField(1024) | NO | UNIQUE |
| bucket | CharField(255) | NO |  |
| key | CharField(1024) | NO |  |
| title | CharField(512) | NO | blank 허용 |
| content_type | CharField(128) | NO | blank 허용 |
| status | CharField(20) | NO | choices, default=`pending` |
| metadata | JSONField | NO | blank 허용, default=dict |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

Indexes:
- `Index(bucket, key)`
- `Index(status, created_at)`

### 7.2. `doc_chunks` (DocChunk)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| document_id | ForeignKey(Document) | NO | FK -> `documents.id`, on_delete=CASCADE |
| chunk_index | PositiveIntegerField | NO |  |
| chunk_text | TextField | NO |  |
| metadata | JSONField | NO | blank 허용, default=dict |
| token_count | PositiveIntegerField | NO | default=0 |
| embedding | VectorField(1024) | NO | pgvector |
| created_at | DateTimeField(auto_now_add) | NO |  |

Constraints:
- `Unique(document_id, chunk_index)` (name=`uq_doc_chunk_index`)

Indexes:
- `Index(document_id, chunk_index)`
- `Index(created_at)`
- (RunSQL) `doc_chunks_embedding_ivfflat` (ivfflat on `embedding`, vector_cosine_ops)

### 7.3. `ingest_jobs` (IngestJob)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| s3_uri | CharField(1024) | NO |  |
| status | CharField(20) | NO | choices, default=`queued` |
| error_message | TextField | NO | blank 허용 |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |

Indexes:
- `Index(status, created_at)`

## 8) app_settings

### 8.1. `app_settings_appsetting` (AppSetting)

| 컬럼 | Django 타입 | NULL | 제약/설명 |
|---|---|---:|---|
| id | (implicit) | NO | PK |
| key | CharField(100) | NO | UNIQUE |
| value | TextField | NO |  |
| created_at | DateTimeField(auto_now_add) | NO |  |
| updated_at | DateTimeField(auto_now) | NO |  |
