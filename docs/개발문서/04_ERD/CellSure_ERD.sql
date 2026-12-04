-- 2026-11-16 문서 주석 정렬(AD-01·05·08·09·15, FR-M1-08·12, FR-M2-10·12·13)
-- 정규 금액/차이값은 천원. 기존 필드를 활용하고 원 단위 중복 열을 추가하지 않는다.
-- 임계 경계는 >, 기본 결합은 OR(팀결정). 기준값 0은 비율 NULL 및 금액 판정.
-- 정상 해석 불가 형식 오류는 제출 파일 전체 파싱·적재 차단, 부분 적재 없음.
-- 중복 비교 키 의심은 비차단 확인 필요, 내용상 경고는 갭 탐지 계속.
-- MVP 임계는 사용자 설정 공통 한 벌. 0·음수·신규/삭제·부호 전환은 금액 판정·비율 제외.
-- 금액 임계 비활성 시 예외 처리는 미결. 중복 의심의 자동 삭제·병합·선택·합산 제외 없음.
-- 빈칸 0 변환 사실의 표시/저장과 잔여 오류 유형은 미결.
-- 11/18 첨부1 줄 키 확정(FN-VE-03). OpEx는 시트|팀Code|예산Code|실행과제Code, 매출은 시트|A|B|C|D.
-- 11/20 E14 비차단 합의. 월별 합계와 다르면 SUM_MISMATCH로 표시.
-- 첨부1 파일 검증 차단 응답은 HTTP 422 UPLOAD_BLOCKED 및 error.details[](API-UP-03).
-- =====================================================================
-- CellSure ERD — PostgreSQL DDL (논리 설계 검증용)
-- 원본: 04_ERD/CellSure_ERD 'Mermaid 전체 ERD' (11/9 기준, 32개 테이블)
-- 기준: 같은 문서 'DDL에 포함한 것과 별도 구현'
-- 운영 스키마는 be/cellsure/src/main/resources/db/migration/의 Flyway V1~V5를 따른다.
-- V5__mobile_and_agent_messages.sql(CELL-216)의 모바일·대화 4테이블은 CellSure_ERD의 V5 확장과 마이그레이션을 참조한다.
-- V3__agent_proposals.sql(CELL-200)이 33번째 테이블을 정의한다. 이 설계 검증용 DDL은 기존 32개 테이블 기준이다.
--   포함: 단일 PK, FK, 복합 UNIQUE, 중복 경로 복합 FK 3종, 자기 참조 금지,
--         행 내부 CHECK(기간·인식 수·갭 종류·검색 출처 조합·반려 사유), FK 인덱스
--   미포함(서비스 계층): 원장·양식 소유 범위, 계보 순환, 승인/철회 트랜잭션,
--         첨부2·3 업무 차단, 정·부 최소 인원, 권한, 필드 암호화(Q-I3 미결),
--         자기 파일 승인·반려 금지(11/9: 요청자 = document_versions.app_user_id 이면 서비스에서 거부)
-- 11/9 정렬: 테이블·컬럼 구조 변경 없음. 주석만 고침(시나리오 = 저장 시점 스냅샷, Contingency = 월별 전사 총액).
-- 상태 코드 문자열은 설계용이다. 확정 전이라 업무 상태 enum CHECK는 두지 않았다.
-- 타입: string→text, json→jsonb, int→integer. numeric/text/jsonb는 합성 데이터 검증용.
-- 순환 참조(ledgers·document_versions ↔ review_events 등)가 있어 FK는 끝에서 ALTER로 추가한다.
-- =====================================================================

BEGIN;

-- ---------------------------------------------------------------------
-- 1. 사용자와 권한
-- ---------------------------------------------------------------------
CREATE TABLE organizations (
    organization_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_key         text        NOT NULL UNIQUE,
    organization_kind        text        NOT NULL,          -- TEAM 또는 COMPANY
    organization_name        text        NOT NULL,
    organization_active      boolean     NOT NULL DEFAULT true,
    organization_created_at  timestamptz NOT NULL DEFAULT now(),
    organization_updated_at  timestamptz NOT NULL DEFAULT now(),
    organization_row_version integer     NOT NULL DEFAULT 1
);

CREATE TABLE app_users (
    app_user_id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app_user_oauth_subject text        NOT NULL UNIQUE,     -- Google sub
    app_user_email         text        NOT NULL,
    app_user_display_name  text        NOT NULL,
    app_user_role          text        NOT NULL,            -- ORG_MEMBER 또는 PLANNER
    app_user_active        boolean     NOT NULL DEFAULT true,
    app_user_created_at    timestamptz NOT NULL DEFAULT now(),
    app_user_updated_at    timestamptz NOT NULL DEFAULT now(),
    app_user_row_version   integer     NOT NULL DEFAULT 1
);

CREATE TABLE organization_members (
    organization_member_id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id                    bigint      NOT NULL,
    app_user_id                        bigint      NOT NULL,
    organization_member_responsibility text        NOT NULL,  -- PRIMARY 또는 BACKUP
    organization_member_receive_ping   boolean     NOT NULL DEFAULT true,
    organization_member_active         boolean     NOT NULL DEFAULT true,
    organization_member_assigned_at    timestamptz NOT NULL DEFAULT now(),
    organization_member_updated_at     timestamptz NOT NULL DEFAULT now(),
    organization_member_row_version    integer     NOT NULL DEFAULT 1,
    UNIQUE (organization_id, app_user_id)
);

-- ---------------------------------------------------------------------
-- 2. 양식과 버전
-- ---------------------------------------------------------------------
CREATE TABLE file_assets (
    file_asset_id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    file_asset_storage_key   text        NOT NULL UNIQUE,   -- S3 객체 키
    file_asset_original_name text        NOT NULL,
    file_asset_file_format   text        NOT NULL,
    file_asset_sha256        text        NOT NULL,
    file_asset_size_bytes    bigint      NOT NULL CHECK (file_asset_size_bytes >= 0),
    file_asset_data_origin   text        NOT NULL,          -- SYNTHETIC MASKED REAL
    app_user_id              bigint      NOT NULL,          -- 업로더
    file_asset_uploaded_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE templates (
    template_id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    template_key            text        NOT NULL UNIQUE,
    template_name           text        NOT NULL,
    template_subject_kind   text        NOT NULL,           -- TEAM 또는 COMPANY
    template_active         boolean     NOT NULL DEFAULT true,
    template_workflow_scope text        NOT NULL,           -- FULL_REVIEW(첨부1) 또는 PARSE_ONLY(첨부2·3)
    template_updated_at     timestamptz NOT NULL DEFAULT now(),
    template_row_version    integer     NOT NULL DEFAULT 1
);

CREATE TABLE template_revisions (
    template_revision_id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    template_id                      bigint      NOT NULL,
    template_revision_revision_no    integer     NOT NULL,
    template_revision_mapping_rules  jsonb       NOT NULL,
    template_revision_status         text        NOT NULL,  -- DRAFT 또는 CONFIRMED
    confirmed_by_app_user_id         bigint,                -- 규칙 확인자
    template_revision_confirmed_at   timestamptz,
    template_revision_gap_error_rules jsonb      NOT NULL,
    created_by_app_user_id           bigint      NOT NULL,  -- 양식 설정 작성자
    template_revision_created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (template_id, template_revision_revision_no),
    -- 확인자와 확인 시각은 함께 채운다
    CHECK ((confirmed_by_app_user_id IS NULL) = (template_revision_confirmed_at IS NULL))
);

CREATE TABLE reference_codes (
    reference_code_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    template_revision_id       bigint NOT NULL,
    reference_code_code_kind   text   NOT NULL,
    reference_code_code_value  text   NOT NULL,
    reference_code_label       text   NOT NULL,
    parent_reference_code_id   bigint,
    reference_code_attributes  jsonb,
    UNIQUE (template_revision_id, reference_code_code_kind, reference_code_code_value),
    CHECK (parent_reference_code_id <> reference_code_id)
);

CREATE TABLE ledgers (
    ledger_id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    organization_id         bigint      NOT NULL,
    template_id             bigint      NOT NULL,
    ledger_planning_year    integer     NOT NULL,
    plan_review_event_id    bigint,                         -- 연초 계획 기준 승인
    current_review_event_id bigint,                         -- 현재 반영 승인
    ledger_name             text        NOT NULL,
    ledger_updated_at       timestamptz NOT NULL DEFAULT now(),
    ledger_row_version      integer     NOT NULL DEFAULT 1,
    UNIQUE (organization_id, template_id, ledger_planning_year)
);

CREATE TABLE document_versions (
    document_version_id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ledger_id                           bigint      NOT NULL,
    file_asset_id                       bigint      NOT NULL,
    cycle_target_id                     bigint,
    document_version_version_no         integer     NOT NULL,
    comparison_baseline_review_event_id bigint,             -- 업로드 시 고정한 최신 승인, 이후 불변
    document_version_upload_comment     text        NOT NULL,
    document_version_actual_through_month integer   CHECK (document_version_actual_through_month BETWEEN 1 AND 12),
    document_version_workflow_status    text,               -- 세부 코드 미결, 첨부2·3은 NULL
    app_user_id                         bigint      NOT NULL, -- 작성자 = 업로더. 승인·반려 요청자와 같으면 서비스에서 거부(11/9)
    document_version_created_at         timestamptz NOT NULL DEFAULT now(),
    previous_document_version_id        bigint,
    superseded_by_document_version_id   bigint,
    plan_baseline_review_event_id       bigint,
    document_version_updated_at         timestamptz NOT NULL DEFAULT now(),
    document_version_row_version        integer     NOT NULL DEFAULT 1,
    UNIQUE (ledger_id, document_version_version_no),
    CHECK (previous_document_version_id <> document_version_id),
    CHECK (superseded_by_document_version_id <> document_version_id)
);

-- ---------------------------------------------------------------------
-- 3. 파싱과 정규값
-- ---------------------------------------------------------------------
CREATE TABLE parse_runs (
    parse_run_id                    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_version_id             bigint      NOT NULL,
    template_revision_id            bigint      NOT NULL,
    parse_run_parser_version        text        NOT NULL,
    parse_run_status                text        NOT NULL,   -- QUEUED RUNNING SUCCEEDED FAILED
    parse_run_candidate_cell_count  integer     NOT NULL DEFAULT 0,
    parse_run_recognized_cell_count integer     NOT NULL DEFAULT 0,
    parse_run_started_at            timestamptz,
    parse_run_completed_at          timestamptz,
    UNIQUE (parse_run_id, document_version_id),            -- review_events 복합 FK 대상
    CHECK (parse_run_candidate_cell_count >= 0),
    CHECK (parse_run_recognized_cell_count BETWEEN 0 AND parse_run_candidate_cell_count),
    CHECK (parse_run_completed_at >= parse_run_started_at)
);

CREATE TABLE version_sheets (
    version_sheet_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parse_run_id                  bigint  NOT NULL,
    version_sheet_sheet_name      text    NOT NULL,
    version_sheet_sheet_order     integer NOT NULL,
    version_sheet_sheet_role      text    NOT NULL,         -- SUMMARY DETAIL CODE OTHER
    version_sheet_layout_snapshot jsonb   NOT NULL,
    UNIQUE (parse_run_id, version_sheet_sheet_order),
    UNIQUE (version_sheet_id, parse_run_id)                 -- data_rows 복합 FK 대상
);

CREATE TABLE data_rows (
    data_row_id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parse_run_id               bigint  NOT NULL,
    version_sheet_id           bigint  NOT NULL,
    organization_id            bigint,
    data_row_source_row        integer NOT NULL CHECK (data_row_source_row >= 1),
    data_row_business_key      text,
    data_row_account_key       text,
    data_row_account_path      text,
    data_row_row_role          text    NOT NULL,            -- DETAIL SUBTOTAL TOTAL
    data_row_dimensions        jsonb   NOT NULL,
    data_row_calculation_basis text,
    UNIQUE (version_sheet_id, data_row_source_row),
    UNIQUE (data_row_id, parse_run_id)                      -- cell_values 복합 FK 대상
);

CREATE TABLE cell_values (
    cell_value_id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    parse_run_id                 bigint  NOT NULL,
    data_row_id                  bigint  NOT NULL,
    cell_value_source_cell       text    NOT NULL,
    cell_value_period_start      date,
    cell_value_period_end        date,
    cell_value_period_kind       text,                      -- MONTH QUARTER YEAR
    cell_value_value_type        text,                      -- PLAN ACTUAL ESTIMATE
    cell_value_value_kind        text,                      -- AMOUNT RATIO COUNT PER_SHARE
    cell_value_unit_code         text,
    cell_value_normalized_value  numeric,
    cell_value_raw_value         text,
    cell_value_unit_multiplier   numeric,
    cell_value_recognition_status text   NOT NULL,          -- RECOGNIZED 또는 NEEDS_REVIEW
    UNIQUE (data_row_id, cell_value_source_cell),
    CHECK ((cell_value_period_start IS NULL) = (cell_value_period_end IS NULL)),
    CHECK (cell_value_period_start <= cell_value_period_end)
);

CREATE TABLE cell_contributions (
    cell_contribution_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    summary_cell_value_id         bigint  NOT NULL,
    detail_cell_value_id          bigint  NOT NULL,
    cell_contribution_coefficient numeric NOT NULL DEFAULT 1,
    UNIQUE (summary_cell_value_id, detail_cell_value_id),
    CHECK (summary_cell_value_id <> detail_cell_value_id)
);

CREATE TABLE parse_issues (
    parse_issue_id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    current_parse_run_id     bigint NOT NULL,
    version_sheet_id         bigint,
    parse_issue_source_range text,
    parse_issue_issue_type   text   NOT NULL,               -- 누락 입력범위 위치 코드 합계 오타 확정값변동
    parse_issue_severity     text   NOT NULL,
    parse_issue_detail       jsonb  NOT NULL,
    baseline_parse_run_id    bigint,
    CHECK (baseline_parse_run_id <> current_parse_run_id)
);

-- ---------------------------------------------------------------------
-- 4. 회차와 갭
-- ---------------------------------------------------------------------
CREATE TABLE gap_policies (
    gap_policy_id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gap_policy_revision_no        integer     NOT NULL UNIQUE,
    gap_policy_rate_threshold     numeric,
    gap_policy_amount_threshold   numeric,
    gap_policy_threshold_operator text        NOT NULL,     -- AND/OR 저장값. 기본 OR 팀결정; 경계 >; 나머지 설정 D-05
    gap_policy_exception_rules    jsonb       NOT NULL,
    gap_policy_ping_rules         jsonb       NOT NULL,
    app_user_id                   bigint      NOT NULL,     -- 설정자
    gap_policy_created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE collection_cycles (
    collection_cycle_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_cycle_planning_year   integer     NOT NULL,
    collection_cycle_collection_month date       NOT NULL,
    gap_policy_id                    bigint      NOT NULL,
    collection_cycle_due_at          timestamptz,
    collection_cycle_status          text        NOT NULL,  -- NOT_OPENED(미개시)·OPEN·CLOSED (V7)
    collection_cycle_updated_at      timestamptz NOT NULL DEFAULT now(),
    collection_cycle_row_version     integer     NOT NULL DEFAULT 1,
    UNIQUE (collection_cycle_planning_year, collection_cycle_collection_month),
    CHECK (EXTRACT(DAY FROM collection_cycle_collection_month) = 1)  -- 월은 1일로 저장
);

CREATE TABLE cycle_targets (
    cycle_target_id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_cycle_id       bigint      NOT NULL,
    ledger_id                 bigint      NOT NULL,
    cycle_target_requested_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (collection_cycle_id, ledger_id)
);

CREATE TABLE gap_comparisons (
    gap_comparison_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    cycle_target_id                bigint      NOT NULL,
    current_parse_run_id           bigint      NOT NULL,
    baseline_parse_run_id          bigint      NOT NULL,
    gap_comparison_comparison_kind text        NOT NULL,
    gap_comparison_engine_version  text        NOT NULL,
    gap_comparison_created_at      timestamptz NOT NULL DEFAULT now(),
    CHECK (gap_comparison_comparison_kind IN ('PLAN_VS_CURRENT', 'PREVIOUS_VS_CURRENT')),
    CHECK (current_parse_run_id <> baseline_parse_run_id)
);

CREATE TABLE gap_cells (
    gap_cell_id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gap_comparison_id          bigint  NOT NULL,
    baseline_cell_value_id     bigint,                      -- 신규 행이면 NULL
    current_cell_value_id      bigint,                      -- 삭제 행이면 NULL
    gap_cell_match_key         text    NOT NULL,
    gap_cell_change_kind       text    NOT NULL,            -- CHANGED ADDED REMOVED SIGN_CHANGED
    gap_cell_delta_value       numeric,
    gap_cell_delta_rate        numeric,                     -- 기준 0이면 NULL
    gap_cell_exceeds_threshold boolean NOT NULL,
    UNIQUE (gap_comparison_id, gap_cell_match_key),
    CHECK (baseline_cell_value_id IS NOT NULL OR current_cell_value_id IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- 5. 소명과 승인
-- ---------------------------------------------------------------------
CREATE TABLE gap_reasons (
    gap_reason_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_version_id   bigint      NOT NULL,
    app_user_id           bigint      NOT NULL,             -- 최초 작성자
    gap_reason_created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE reason_revisions (
    reason_revision_id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    gap_reason_id                bigint      NOT NULL,
    reason_revision_revision_no  integer     NOT NULL,
    reason_revision_reason_kind  text        NOT NULL,
    based_on_reason_revision_id  bigint,                    -- 정리본이 참고한 원문 개정
    reason_revision_content      text        NOT NULL,
    app_user_id                  bigint      NOT NULL,      -- 개정 작성자
    reason_revision_written_at   timestamptz NOT NULL DEFAULT now(),
    reason_revision_submitted_at timestamptz,
    reason_revision_updated_at   timestamptz NOT NULL DEFAULT now(),
    reason_revision_row_version  integer     NOT NULL DEFAULT 1,
    UNIQUE (gap_reason_id, reason_revision_revision_no),
    CHECK (reason_revision_reason_kind IN ('ORIGINAL', 'PLANNING')),
    CHECK (based_on_reason_revision_id <> reason_revision_id),
    -- 원문은 참고 개정이 없다
    CHECK (reason_revision_reason_kind = 'PLANNING' OR based_on_reason_revision_id IS NULL)
);

CREATE TABLE reason_gaps (
    reason_gap_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    reason_revision_id bigint NOT NULL,
    gap_cell_id        bigint NOT NULL,
    UNIQUE (reason_revision_id, gap_cell_id)
);

CREATE TABLE review_events (
    review_event_id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_version_id               bigint      NOT NULL,
    parse_run_id                      bigint,               -- 대체 사건은 NULL 가능
    review_event_action               text        NOT NULL, -- SUBMIT APPROVE REJECT REVOKE SUPERSEDE (설계 코드)
    review_event_from_status          text        NOT NULL,
    review_event_to_status            text        NOT NULL,
    previous_approval_review_event_id bigint,
    revoked_review_event_id           bigint,
    review_event_review_comment       text,
    app_user_id                       bigint      NOT NULL, -- 판단자. 해당 버전 업로더(document_versions.app_user_id)와 같으면 APPROVE·REJECT 불가, 서비스에서 검사(11/9)
    review_event_acted_at             timestamptz NOT NULL DEFAULT now(),
    CHECK (previous_approval_review_event_id <> review_event_id),
    CHECK (revoked_review_event_id <> review_event_id),
    -- 반려 사유는 필수(FR-M3-13), 철회 사유는 선택(FR-M3-15)
    CHECK (review_event_action <> 'REJECT' OR length(btrim(review_event_review_comment)) > 0),
    -- 철회 대상은 REVOKE 사건에만 둔다
    CHECK ((review_event_action = 'REVOKE') = (revoked_review_event_id IS NOT NULL))
);

CREATE TABLE review_reasons (
    review_reason_id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    review_event_id             bigint NOT NULL,
    gap_reason_id               bigint NOT NULL,
    original_reason_revision_id bigint NOT NULL,
    planning_reason_revision_id bigint,
    UNIQUE (review_event_id, gap_reason_id),
    CHECK (planning_reason_revision_id <> original_reason_revision_id)
);

-- ---------------------------------------------------------------------
-- 6. 집계와 시나리오
-- ---------------------------------------------------------------------
CREATE TABLE adjustment_sets (
    adjustment_set_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_cycle_id        bigint      NOT NULL,
    adjustment_set_revision_no integer     NOT NULL,
    app_user_id                bigint      NOT NULL,        -- 경영기획 입력자(경영기획만 입력, 별도 승인 없음. 11/9)
    adjustment_set_created_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (collection_cycle_id, adjustment_set_revision_no)
);

CREATE TABLE adjustment_items (
    adjustment_item_id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    adjustment_set_id            bigint  NOT NULL,
    adjustment_item_period_month date    NOT NULL,
    adjustment_item_account_key  text,                      -- 계정별 조정은 두지 않음(11/9, Q-T4 닫힘). 항상 NULL
    adjustment_item_amount       numeric NOT NULL,         -- 월별 전사 총액 증감. 양수·0·음수 허용. 같은 개정 안 월 중복은 서비스에서 막음
    adjustment_item_reason       text    NOT NULL,         -- 근거
    CHECK (EXTRACT(DAY FROM adjustment_item_period_month) = 1)
);

-- 시나리오 = 저장 시점의 전사 집계(조직별 현재 반영 버전 + Contingency)를 이름 붙여 저장한 스냅샷(11/9).
CREATE TABLE scenarios (
    scenario_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    collection_cycle_id      bigint      NOT NULL,
    template_id              bigint      NOT NULL,
    adjustment_set_id        bigint,                        -- 저장 시점 해당 회차 최신 Contingency 개정, 시스템 기록(없으면 NULL)
    scenario_name            text        NOT NULL,
    scenario_validity_status text        NOT NULL,
    app_user_id              bigint      NOT NULL,          -- 저장자
    scenario_created_at      timestamptz NOT NULL DEFAULT now(),
    scenario_updated_at      timestamptz NOT NULL DEFAULT now(),
    scenario_row_version     integer     NOT NULL DEFAULT 1
);

CREATE TABLE scenario_versions (
    scenario_version_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    scenario_id         bigint NOT NULL,
    ledger_id           bigint NOT NULL,
    review_event_id     bigint NOT NULL,                    -- 저장 시점 원장별 현재 반영 APPROVE 사건. 시스템이 자동 기록(사용자 선택 아님, 11/9). 같은 원장인지는 서비스에서 검사
    UNIQUE (scenario_id, ledger_id)
);

-- ---------------------------------------------------------------------
-- 7. 운영과 검색
-- ---------------------------------------------------------------------
CREATE TABLE notifications (
    notification_id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_version_id              bigint      NOT NULL,
    organization_member_id           bigint      NOT NULL,
    review_event_id                  bigint,
    app_user_id                      bigint,                -- 수동 발송자, 시스템이면 NULL
    notification_kind                text        NOT NULL,  -- PING REMINDER REJECTED
    notification_idempotency_key     text        NOT NULL UNIQUE,  -- 날짜 포함 여부 D-10 미결
    notification_status              text        NOT NULL,  -- PENDING SENDING SENT FAILED
    notification_attempt_count       integer     NOT NULL DEFAULT 0 CHECK (notification_attempt_count >= 0),
    notification_scheduled_at        timestamptz NOT NULL,
    notification_sent_at             timestamptz,
    notification_provider_message_id text,
    gap_comparison_id                bigint,
    notification_updated_at          timestamptz NOT NULL DEFAULT now(),
    notification_row_version         integer     NOT NULL DEFAULT 1
);

-- 추가 전용: 앱 계정에 UPDATE·DELETE 권한을 주지 않는다(README 9장)
CREATE TABLE audit_events (
    audit_event_id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    app_user_id                 bigint,                     -- 시스템이면 NULL
    audit_event_action          text        NOT NULL,
    audit_event_target_type     text        NOT NULL,
    audit_event_target_key      text        NOT NULL,       -- FK 아님
    audit_event_redacted_detail jsonb,
    audit_event_occurred_at     timestamptz NOT NULL DEFAULT now()
);

-- 고도화(Agent) 전용. MVP에는 포함하지 않는다
CREATE TABLE search_documents (
    search_document_id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    approval_review_event_id            bigint,
    cell_value_id                       bigint,
    reason_revision_id                  bigint,
    search_document_source_kind         text        NOT NULL,
    search_document_vector_document_key text        NOT NULL UNIQUE,
    search_document_embedding_version   text        NOT NULL,
    search_document_index_status        text        NOT NULL,  -- PENDING READY REVOKED FAILED
    rejection_review_event_id           bigint,
    search_document_updated_at          timestamptz NOT NULL DEFAULT now(),
    search_document_row_version         integer     NOT NULL DEFAULT 1,
    CHECK (search_document_source_kind IN ('BASIS', 'ORIGINAL', 'PLANNING', 'REJECTION')),
    -- 출처 종류별 필수 참조 조합. 반려 사유는 승인 범위와 분리한다
    CHECK (
        (search_document_source_kind = 'BASIS'
            AND cell_value_id IS NOT NULL AND approval_review_event_id IS NOT NULL
            AND reason_revision_id IS NULL AND rejection_review_event_id IS NULL)
     OR (search_document_source_kind IN ('ORIGINAL', 'PLANNING')
            AND reason_revision_id IS NOT NULL AND approval_review_event_id IS NOT NULL
            AND cell_value_id IS NULL AND rejection_review_event_id IS NULL)
     OR (search_document_source_kind = 'REJECTION'
            AND rejection_review_event_id IS NOT NULL
            AND approval_review_event_id IS NULL AND cell_value_id IS NULL)
    )
);

-- =====================================================================
-- FK (순환 참조 때문에 테이블 생성 후 추가)
-- =====================================================================
ALTER TABLE organization_members
    ADD FOREIGN KEY (organization_id) REFERENCES organizations (organization_id),
    ADD FOREIGN KEY (app_user_id)     REFERENCES app_users (app_user_id);

ALTER TABLE file_assets
    ADD FOREIGN KEY (app_user_id) REFERENCES app_users (app_user_id);

ALTER TABLE template_revisions
    ADD FOREIGN KEY (template_id)              REFERENCES templates (template_id),
    ADD FOREIGN KEY (confirmed_by_app_user_id) REFERENCES app_users (app_user_id),
    ADD FOREIGN KEY (created_by_app_user_id)   REFERENCES app_users (app_user_id);

ALTER TABLE reference_codes
    ADD FOREIGN KEY (template_revision_id)     REFERENCES template_revisions (template_revision_id),
    ADD FOREIGN KEY (parent_reference_code_id) REFERENCES reference_codes (reference_code_id);

ALTER TABLE ledgers
    ADD FOREIGN KEY (organization_id)         REFERENCES organizations (organization_id),
    ADD FOREIGN KEY (template_id)             REFERENCES templates (template_id),
    ADD FOREIGN KEY (plan_review_event_id)    REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (current_review_event_id) REFERENCES review_events (review_event_id);

ALTER TABLE document_versions
    ADD FOREIGN KEY (ledger_id)                           REFERENCES ledgers (ledger_id),
    ADD FOREIGN KEY (file_asset_id)                       REFERENCES file_assets (file_asset_id),
    ADD FOREIGN KEY (cycle_target_id)                     REFERENCES cycle_targets (cycle_target_id),
    ADD FOREIGN KEY (comparison_baseline_review_event_id) REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (app_user_id)                         REFERENCES app_users (app_user_id),
    ADD FOREIGN KEY (previous_document_version_id)        REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (superseded_by_document_version_id)   REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (plan_baseline_review_event_id)       REFERENCES review_events (review_event_id);

ALTER TABLE parse_runs
    ADD FOREIGN KEY (document_version_id)  REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (template_revision_id) REFERENCES template_revisions (template_revision_id);

ALTER TABLE version_sheets
    ADD FOREIGN KEY (parse_run_id) REFERENCES parse_runs (parse_run_id);

ALTER TABLE data_rows
    ADD FOREIGN KEY (parse_run_id)    REFERENCES parse_runs (parse_run_id),
    ADD FOREIGN KEY (organization_id) REFERENCES organizations (organization_id),
    -- ② 행의 파싱 실행 = 시트의 파싱 실행
    ADD FOREIGN KEY (version_sheet_id, parse_run_id)
        REFERENCES version_sheets (version_sheet_id, parse_run_id);

ALTER TABLE cell_values
    ADD FOREIGN KEY (parse_run_id) REFERENCES parse_runs (parse_run_id),
    -- ① 셀의 파싱 실행 = 행의 파싱 실행
    ADD FOREIGN KEY (data_row_id, parse_run_id)
        REFERENCES data_rows (data_row_id, parse_run_id);

ALTER TABLE cell_contributions
    ADD FOREIGN KEY (summary_cell_value_id) REFERENCES cell_values (cell_value_id),
    ADD FOREIGN KEY (detail_cell_value_id)  REFERENCES cell_values (cell_value_id);

ALTER TABLE parse_issues
    ADD FOREIGN KEY (current_parse_run_id)  REFERENCES parse_runs (parse_run_id),
    ADD FOREIGN KEY (version_sheet_id)      REFERENCES version_sheets (version_sheet_id),
    ADD FOREIGN KEY (baseline_parse_run_id) REFERENCES parse_runs (parse_run_id);

ALTER TABLE gap_policies
    ADD FOREIGN KEY (app_user_id) REFERENCES app_users (app_user_id);

ALTER TABLE collection_cycles
    ADD FOREIGN KEY (gap_policy_id) REFERENCES gap_policies (gap_policy_id);

ALTER TABLE cycle_targets
    ADD FOREIGN KEY (collection_cycle_id) REFERENCES collection_cycles (collection_cycle_id),
    ADD FOREIGN KEY (ledger_id)           REFERENCES ledgers (ledger_id);

ALTER TABLE gap_comparisons
    ADD FOREIGN KEY (cycle_target_id)       REFERENCES cycle_targets (cycle_target_id),
    ADD FOREIGN KEY (current_parse_run_id)  REFERENCES parse_runs (parse_run_id),
    ADD FOREIGN KEY (baseline_parse_run_id) REFERENCES parse_runs (parse_run_id);

ALTER TABLE gap_cells
    ADD FOREIGN KEY (gap_comparison_id)      REFERENCES gap_comparisons (gap_comparison_id),
    ADD FOREIGN KEY (baseline_cell_value_id) REFERENCES cell_values (cell_value_id),
    ADD FOREIGN KEY (current_cell_value_id)  REFERENCES cell_values (cell_value_id);

ALTER TABLE gap_reasons
    ADD FOREIGN KEY (document_version_id) REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (app_user_id)         REFERENCES app_users (app_user_id);

ALTER TABLE reason_revisions
    ADD FOREIGN KEY (gap_reason_id)               REFERENCES gap_reasons (gap_reason_id),
    ADD FOREIGN KEY (based_on_reason_revision_id) REFERENCES reason_revisions (reason_revision_id),
    ADD FOREIGN KEY (app_user_id)                 REFERENCES app_users (app_user_id);

ALTER TABLE reason_gaps
    ADD FOREIGN KEY (reason_revision_id) REFERENCES reason_revisions (reason_revision_id),
    ADD FOREIGN KEY (gap_cell_id)        REFERENCES gap_cells (gap_cell_id);

ALTER TABLE review_events
    ADD FOREIGN KEY (document_version_id)               REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (previous_approval_review_event_id) REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (revoked_review_event_id)           REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (app_user_id)                       REFERENCES app_users (app_user_id),
    -- ③ 판단 당시 파싱 실행은 같은 파일 버전의 것이어야 한다(parse_run_id NULL이면 검사 생략)
    ADD FOREIGN KEY (parse_run_id, document_version_id)
        REFERENCES parse_runs (parse_run_id, document_version_id);

ALTER TABLE review_reasons
    ADD FOREIGN KEY (review_event_id)             REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (gap_reason_id)               REFERENCES gap_reasons (gap_reason_id),
    ADD FOREIGN KEY (original_reason_revision_id) REFERENCES reason_revisions (reason_revision_id),
    ADD FOREIGN KEY (planning_reason_revision_id) REFERENCES reason_revisions (reason_revision_id);

ALTER TABLE adjustment_sets
    ADD FOREIGN KEY (collection_cycle_id) REFERENCES collection_cycles (collection_cycle_id),
    ADD FOREIGN KEY (app_user_id)         REFERENCES app_users (app_user_id);

ALTER TABLE adjustment_items
    ADD FOREIGN KEY (adjustment_set_id) REFERENCES adjustment_sets (adjustment_set_id);

ALTER TABLE scenarios
    ADD FOREIGN KEY (collection_cycle_id) REFERENCES collection_cycles (collection_cycle_id),
    ADD FOREIGN KEY (template_id)         REFERENCES templates (template_id),
    ADD FOREIGN KEY (adjustment_set_id)   REFERENCES adjustment_sets (adjustment_set_id),
    ADD FOREIGN KEY (app_user_id)         REFERENCES app_users (app_user_id);

ALTER TABLE scenario_versions
    ADD FOREIGN KEY (scenario_id)     REFERENCES scenarios (scenario_id),
    ADD FOREIGN KEY (ledger_id)       REFERENCES ledgers (ledger_id),
    ADD FOREIGN KEY (review_event_id) REFERENCES review_events (review_event_id);

ALTER TABLE notifications
    ADD FOREIGN KEY (document_version_id)    REFERENCES document_versions (document_version_id),
    ADD FOREIGN KEY (organization_member_id) REFERENCES organization_members (organization_member_id),
    ADD FOREIGN KEY (review_event_id)        REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (app_user_id)            REFERENCES app_users (app_user_id),
    ADD FOREIGN KEY (gap_comparison_id)      REFERENCES gap_comparisons (gap_comparison_id);

ALTER TABLE audit_events
    ADD FOREIGN KEY (app_user_id) REFERENCES app_users (app_user_id);

ALTER TABLE search_documents
    ADD FOREIGN KEY (approval_review_event_id)  REFERENCES review_events (review_event_id),
    ADD FOREIGN KEY (cell_value_id)             REFERENCES cell_values (cell_value_id),
    ADD FOREIGN KEY (reason_revision_id)        REFERENCES reason_revisions (reason_revision_id),
    ADD FOREIGN KEY (rejection_review_event_id) REFERENCES review_events (review_event_id);

-- =====================================================================
-- FK 인덱스 (PK·UNIQUE 인덱스의 선두 컬럼으로 이미 덮이는 FK는 생략)
-- =====================================================================
CREATE INDEX ON organization_members (app_user_id);
CREATE INDEX ON file_assets (app_user_id);
CREATE INDEX ON template_revisions (confirmed_by_app_user_id);
CREATE INDEX ON template_revisions (created_by_app_user_id);
CREATE INDEX ON reference_codes (parent_reference_code_id);
CREATE INDEX ON ledgers (template_id);
CREATE INDEX ON ledgers (plan_review_event_id);
CREATE INDEX ON ledgers (current_review_event_id);
CREATE INDEX ON document_versions (file_asset_id);
CREATE INDEX ON document_versions (cycle_target_id);
CREATE INDEX ON document_versions (comparison_baseline_review_event_id);
CREATE INDEX ON document_versions (app_user_id);
CREATE INDEX ON document_versions (previous_document_version_id);
CREATE INDEX ON document_versions (superseded_by_document_version_id);
CREATE INDEX ON document_versions (plan_baseline_review_event_id);
CREATE INDEX ON parse_runs (document_version_id);
CREATE INDEX ON parse_runs (template_revision_id);
CREATE INDEX ON data_rows (parse_run_id);
CREATE INDEX ON data_rows (organization_id);
CREATE INDEX ON cell_values (parse_run_id);              -- 버전별 셀 조회 최적화(README 9장)
CREATE INDEX ON cell_contributions (detail_cell_value_id);
CREATE INDEX ON parse_issues (current_parse_run_id);
CREATE INDEX ON parse_issues (version_sheet_id);
CREATE INDEX ON parse_issues (baseline_parse_run_id);
CREATE INDEX ON gap_policies (app_user_id);
CREATE INDEX ON collection_cycles (gap_policy_id);
CREATE INDEX ON cycle_targets (ledger_id);
CREATE INDEX ON gap_comparisons (cycle_target_id);
CREATE INDEX ON gap_comparisons (current_parse_run_id);
CREATE INDEX ON gap_comparisons (baseline_parse_run_id);
CREATE INDEX ON gap_cells (baseline_cell_value_id);
CREATE INDEX ON gap_cells (current_cell_value_id);
CREATE INDEX ON gap_reasons (document_version_id);
CREATE INDEX ON gap_reasons (app_user_id);
CREATE INDEX ON reason_revisions (based_on_reason_revision_id);
CREATE INDEX ON reason_revisions (app_user_id);
CREATE INDEX ON reason_gaps (gap_cell_id);
CREATE INDEX ON review_events (document_version_id);
CREATE INDEX ON review_events (parse_run_id, document_version_id);
CREATE INDEX ON review_events (previous_approval_review_event_id);
CREATE INDEX ON review_events (revoked_review_event_id);
CREATE INDEX ON review_events (app_user_id);
CREATE INDEX ON review_reasons (gap_reason_id);
CREATE INDEX ON review_reasons (original_reason_revision_id);
CREATE INDEX ON review_reasons (planning_reason_revision_id);
CREATE INDEX ON adjustment_sets (app_user_id);
CREATE INDEX ON adjustment_items (adjustment_set_id);
CREATE INDEX ON scenarios (collection_cycle_id);
CREATE INDEX ON scenarios (template_id);
CREATE INDEX ON scenarios (adjustment_set_id);
CREATE INDEX ON scenarios (app_user_id);
CREATE INDEX ON scenario_versions (ledger_id);
CREATE INDEX ON scenario_versions (review_event_id);
CREATE INDEX ON notifications (document_version_id);
CREATE INDEX ON notifications (organization_member_id);
CREATE INDEX ON notifications (review_event_id);
CREATE INDEX ON notifications (app_user_id);
CREATE INDEX ON notifications (gap_comparison_id);
CREATE INDEX ON audit_events (app_user_id);
CREATE INDEX ON search_documents (approval_review_event_id);
CREATE INDEX ON search_documents (cell_value_id);
CREATE INDEX ON search_documents (reason_revision_id);
CREATE INDEX ON search_documents (rejection_review_event_id);

COMMIT;
