-- 모바일 확인 비서 앱(CELL-216, 고도화). 마이그레이션이 기준이고 ERD 문서는 PM이 따로 갱신한다.

-- 1. 앱 로그인. 앱은 브라우저 세션 쿠키를 쓰지 못한다(Google은 앱 안 WebView 로그인을 막는다).
--    시스템 브라우저(Custom Tabs)로 Google 로그인 → BE가 일회용 코드를 앱 딥링크로 → 앱이 코드를 앱 토큰으로 바꾼다.
--    코드·토큰은 SHA-256 해시(hex)만 둔다.
CREATE TABLE mobile_login_codes (
    mobile_login_code_hash       text        PRIMARY KEY,
    app_user_id                  bigint      NOT NULL REFERENCES app_users (app_user_id) ON DELETE CASCADE,
    mobile_login_code_expires_at timestamptz NOT NULL,
    mobile_login_code_used_at    timestamptz,
    mobile_login_code_created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE mobile_sessions (
    mobile_session_id           bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app_user_id                 bigint      NOT NULL REFERENCES app_users (app_user_id) ON DELETE CASCADE,
    mobile_session_token_hash   text        NOT NULL UNIQUE,
    mobile_session_created_at   timestamptz NOT NULL DEFAULT now(),
    mobile_session_expires_at   timestamptz NOT NULL,
    mobile_session_last_used_at timestamptz,
    mobile_session_revoked_at   timestamptz
);
CREATE INDEX ON mobile_sessions (app_user_id);

-- 2. 푸시 받을 기기. 앱 로그인(세션)에 묶여 로그아웃하면 함께 지워진다. 같은 토큰은 마지막으로 등록한 세션 것이다.
CREATE TABLE mobile_devices (
    mobile_device_id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mobile_session_id        bigint      NOT NULL REFERENCES mobile_sessions (mobile_session_id) ON DELETE CASCADE,
    app_user_id              bigint      NOT NULL REFERENCES app_users (app_user_id) ON DELETE CASCADE,
    mobile_device_push_token text        NOT NULL UNIQUE CHECK (char_length(mobile_device_push_token) BETWEEN 1 AND 4096),
    mobile_device_platform   text        NOT NULL CHECK (mobile_device_platform IN ('ANDROID')),
    mobile_device_created_at timestamptz NOT NULL DEFAULT now(),
    mobile_device_updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON mobile_devices (app_user_id);

-- 3. A2A 대화 기록. Agent끼리 주고받은 메시지를 업무 건(문서 버전 또는 수집 회차) 단위로 남긴다.
--    AX의 A2A Task는 각 Agent 프로세스 메모리에만 있어 재시작하면 사라지고 BE·FE가 읽을 수 없었다.
--    사람은 그 버전·회차를 볼 수 있을 때만 읽는다. 본문에 금액이 들어갈 수 있다(가명화하지 않은 원문).
CREATE TABLE agent_messages (
    agent_message_id         bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_version_id      bigint      REFERENCES document_versions (document_version_id),
    collection_cycle_id      bigint      REFERENCES collection_cycles (collection_cycle_id),
    agent_proposal_id        bigint      REFERENCES agent_proposals (agent_proposal_id),
    agent_message_from_agent text        NOT NULL CHECK (char_length(agent_message_from_agent) BETWEEN 1 AND 100),
    agent_message_to_agent   text        NOT NULL CHECK (char_length(agent_message_to_agent) BETWEEN 1 AND 100),
    agent_message_kind       text        NOT NULL CHECK (agent_message_kind ~ '^[A-Z][A-Z0-9_]{0,63}$'),
    agent_message_text       text        NOT NULL CHECK (char_length(agent_message_text) BETWEEN 1 AND 4000),
    agent_message_a2a_task_id text       CHECK (char_length(agent_message_a2a_task_id) <= 100),
    agent_message_recorded_by text       NOT NULL,
    agent_message_created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((document_version_id IS NULL) <> (collection_cycle_id IS NULL))
);
CREATE INDEX ON agent_messages (document_version_id, agent_message_created_at) WHERE document_version_id IS NOT NULL;
CREATE INDEX ON agent_messages (collection_cycle_id, agent_message_created_at) WHERE collection_cycle_id IS NOT NULL;
