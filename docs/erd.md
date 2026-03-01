# ERD (Mermaid)

이 문서는 Django 모델 정의를 기준으로 작성한 ERD이다.

- 표기 규칙
  - PK는 기본 `id`
  - FK 컬럼은 `<target>_id` 형태로 표기
  - `on_delete`는 관계 설명에만 간단히 반영

```mermaid
erDiagram
    accounts_user {
        bigint id PK
        varchar email UK
        varchar name
        int age
        varchar gender
        varchar cognito_sub UK
        datetime last_login_at
        datetime created_at
        datetime updated_at
    }

    analysis_analysisresult {
        bigint id PK
        bigint user_id FK
        varchar character_name
        varchar character_image_url
        text summary
        text tendency_personality
        text tendency_behavior_pattern
        text preference_likes
        text preference_dislikes
        text coaching_tips
        varchar llm_status
        datetime llm_requested_at
        text llm_error
        varchar source_type
        bigint source_id
        datetime created_at
        datetime updated_at
    }

    analysis_egogramtype {
        bigint id PK
        varchar code UK
        text interpretation
        datetime created_at
    }

    psy_psyquestion {
        bigint id PK
        varchar code
        text text
        int order_index
        int scale_min
        int scale_max
        boolean reverse_scored
        datetime created_at
        datetime updated_at
    }

    psy_psytestsession {
        bigint id PK
        bigint user_id FK
        varchar status
        datetime created_at
        datetime completed_at
    }

    psy_psyanswer {
        bigint id PK
        bigint user_id FK
        bigint session_id FK
        bigint question_id FK
        int answer_value
        datetime created_at
    }

    selfcheck_selfcheckentry {
        bigint id PK
        bigint user_id FK
        text hobby
        varchar sleep_pattern
        boolean exercise_flag
        int exercise_per_week
        varchar exercise_type
        varchar pet_type
        varchar mbti
        int outing_per_week
        varchar speech_audio_path
        varchar self_intro_doc_path
        datetime created_at
    }

    quests_questtemplate {
        bigint id PK
        varchar title
        text description
        varchar type
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    quests_userquest {
        bigint id PK
        bigint user_id FK
        bigint quest_template_id FK
        varchar status
        date period_date
        date week_start_date
        datetime created_at
        datetime completed_at
    }

    sns_integration_snschannel {
        bigint id PK
        varchar code UK
        varchar name
        varchar icon_url
        boolean is_active
        datetime created_at
        datetime updated_at
    }

    sns_integration_usersnsaccount {
        bigint id PK
        bigint user_id FK
        bigint sns_channel_id FK
        varchar external_user_id
        varchar display_name
        text access_token
        text refresh_token
        varchar status
        datetime connected_at
        datetime disconnected_at
        datetime created_at
        datetime updated_at
    }

    app_settings_appsetting {
        bigint id PK
        varchar key UK
        text value
        datetime created_at
        datetime updated_at
    }

    accounts_user ||--o{ analysis_analysisresult : "user (CASCADE)"
    accounts_user ||--o{ psy_psytestsession : "user (CASCADE)"
    accounts_user ||--o{ psy_psyanswer : "user (CASCADE)"
    psy_psytestsession ||--o{ psy_psyanswer : "session (SET_NULL)"
    psy_psyquestion ||--o{ psy_psyanswer : "question (CASCADE)"
    accounts_user ||--o{ selfcheck_selfcheckentry : "user (CASCADE)"
    accounts_user ||--o{ quests_userquest : "user (CASCADE)"
    quests_questtemplate ||--o{ quests_userquest : "quest_template (CASCADE)"
    accounts_user ||--o{ sns_integration_usersnsaccount : "user (CASCADE)"
    sns_integration_snschannel ||--o{ sns_integration_usersnsaccount : "sns_channel (CASCADE)"
```
