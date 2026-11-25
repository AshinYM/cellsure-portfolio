-- CELL-200: Agent 제안(확인 대기). AX Agent는 제안만 남기고, 사람이 자기 로그인으로 확정하면 BE가 실행한다.
-- AX의 pending_actions(SQLite)와 칸이 일대일이다: 원안·최종본·확정자·결과를 한 행에 남긴다(감사 기록).
CREATE TABLE agent_proposals (
    agent_proposal_id            bigint      GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    agent_proposal_kind          text        NOT NULL CHECK (agent_proposal_kind IN
                                                 ('SUBMIT_REASON', 'REVIEW_DECISION', 'AGGREGATE_DECISION')),
    agent_proposal_status        text        NOT NULL DEFAULT 'PENDING' CHECK (agent_proposal_status IN
                                                 ('PENDING', 'CONFIRMED', 'DISCARDED', 'FAILED')),
    owner_app_user_id            bigint      NOT NULL REFERENCES app_users (app_user_id),
    agent_proposal_proposed_by   text        NOT NULL,
    agent_proposal_summary       text        NOT NULL,
    document_version_id          bigint      REFERENCES document_versions (document_version_id),
    collection_cycle_id          bigint      REFERENCES collection_cycles (collection_cycle_id),
    agent_proposal_payload       jsonb       NOT NULL,
    agent_proposal_final_payload jsonb,
    agent_proposal_result        jsonb,
    agent_proposal_created_at    timestamptz NOT NULL DEFAULT now(),
    agent_proposal_decided_at    timestamptz,
    decided_by_app_user_id       bigint      REFERENCES app_users (app_user_id),
    agent_proposal_row_version   integer     NOT NULL DEFAULT 1,
    CHECK ((agent_proposal_status = 'PENDING') = (agent_proposal_decided_at IS NULL))
);

CREATE INDEX ON agent_proposals (owner_app_user_id, agent_proposal_status);
CREATE INDEX ON agent_proposals (agent_proposal_decided_at);
