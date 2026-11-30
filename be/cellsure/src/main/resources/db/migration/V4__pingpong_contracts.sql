-- PingPong 실사용 계약(11/27 PM 승인, CELL-200 후속). 마이그레이션이 기준이고 ERD 문서는 PM이 따로 갱신한다.
-- 운영 적용 전 백업을 확인한다(캠퍼스는 V3까지 적용됨). 기존 회차 상태는 OPEN만 있다.

-- 회차 상태 고정과 마감 기록(집계 확정 = 실제 회차 마감·잠금)
ALTER TABLE collection_cycles
    ADD COLUMN collection_cycle_closed_at timestamptz,
    ADD COLUMN closed_by_app_user_id      bigint REFERENCES app_users (app_user_id);
-- 예전 데이터에 CLOSED가 있었다면 마감 시각을 알 수 없으므로 갱신 시각으로 채운다(마감자는 비워 둔다).
UPDATE collection_cycles SET collection_cycle_closed_at = collection_cycle_updated_at
WHERE collection_cycle_status = 'CLOSED' AND collection_cycle_closed_at IS NULL;
ALTER TABLE collection_cycles
    ADD CONSTRAINT collection_cycles_status_check CHECK (collection_cycle_status IN ('OPEN', 'CLOSED')),
    ADD CONSTRAINT collection_cycles_closed_check
        CHECK ((collection_cycle_status = 'CLOSED') = (collection_cycle_closed_at IS NOT NULL));

-- Agent 실행 요청 대기열(FE → BE → AX pull). 알림 중계(API-NT-04·05)와 같은 방식
CREATE TABLE agent_runs (
    agent_run_id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    agent_run_kind          text        NOT NULL CHECK (agent_run_kind IN
                                            ('DRAFT_REASON', 'REVISE_REASON', 'REVIEW_REASONS', 'REVIEW_AGGREGATE', 'ASK')),
    agent_run_status        text        NOT NULL DEFAULT 'PENDING' CHECK (agent_run_status IN
                                            ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    requester_app_user_id   bigint      NOT NULL REFERENCES app_users (app_user_id),
    document_version_id     bigint      REFERENCES document_versions (document_version_id),
    collection_cycle_id     bigint      REFERENCES collection_cycles (collection_cycle_id),
    parent_agent_run_id     bigint      REFERENCES agent_runs (agent_run_id),
    agent_run_message       text        NOT NULL CHECK (char_length(agent_run_message) BETWEEN 1 AND 2000),
    agent_run_reply_text    text,
    agent_run_proposal_ids  bigint[]    NOT NULL DEFAULT '{}',
    agent_run_error_code    text,
    agent_run_error_message text,
    agent_run_attempt_count integer     NOT NULL DEFAULT 0 CHECK (agent_run_attempt_count >= 0),
    agent_run_locked_at     timestamptz,
    agent_run_created_at    timestamptz NOT NULL DEFAULT now(),
    agent_run_finished_at   timestamptz,
    agent_run_row_version   integer     NOT NULL DEFAULT 1
);
CREATE INDEX ON agent_runs (agent_run_status, agent_run_created_at);
CREATE INDEX ON agent_runs (requester_app_user_id, agent_run_created_at DESC);

-- 알림: 경영기획(조직 배정 없음)·회차·제안 단위 수신을 담는다
ALTER TABLE notifications
    ALTER COLUMN document_version_id DROP NOT NULL,
    ALTER COLUMN organization_member_id DROP NOT NULL,
    ADD COLUMN recipient_app_user_id bigint REFERENCES app_users (app_user_id),
    ADD COLUMN agent_proposal_id     bigint REFERENCES agent_proposals (agent_proposal_id);
ALTER TABLE notifications
    ADD CONSTRAINT notifications_recipient_check
        CHECK (organization_member_id IS NOT NULL OR recipient_app_user_id IS NOT NULL);
