-- 로컬·개발 DB 전용 합성 시드(기획서 11.2 시연 시나리오, 합성 세트 S02 연간60. S01은 11/23 폐기). 운영 DB에 넣지 않는다.
-- Flyway 경로(src/main/resources/db/migration) 밖에 두어 앱이 자동으로 적용하지 않는다.
--
-- 실행(be/cellsure에서, 마이그레이션을 마친 DB):
--   psql -h localhost -d cellsure -v layout="$(cat src/main/resources/template-layouts/attachment1.json)" -f db/seed/dev_seed.sql
-- 첨부2(연결 합산, CELL-129)도 쓰려면 -v layout2="$(cat src/main/resources/template-layouts/attachment2.json)"를 더한다.
-- 첨부3(CELL-91)도 쓰려면 -v layout3="$(cat src/main/resources/template-layouts/attachment3.json)"를 더한다.
--
-- 다시 실행해도 이미 있는 행은 건너뛴다(자연 키 ON CONFLICT DO NOTHING).
-- 값은 모두 합성이다. 갭 기준은 AI/Data 합성 프로필(ai-data/threshold_profile.json, SYN-01)을 따른다.
--
-- 사용자는 개발용 X-User-Id 인증(CELLSURE_DEV_USER_HEADER=true)으로 쓰는 계정이다. Google 로그인 계정과는 별개다.
-- 경영기획은 두 명이다. 자기가 올린 파일은 다른 경영기획 담당자가 승인한다(FR-M3-10).
--
-- organization_key는 업로드할 합성 첨부1의 조직코드 시트 사업부코드와 같아야 행마다 조직이 붙는다.
-- 다르면 업로드·갭 계산은 되지만 조직을 못 정한 칸이 모두 확인 필요(NEEDS_REVIEW)가 되어 인식률이 0이 된다
-- (11/16 시험 DB 확인). 사업부코드는 현업 코드라 이 파일·git에 적지 않는다(AI/Data 전달 11/16, docs/security.md).
-- psql 변수 org_a~org_e로 넘기고, 넘기지 않으면 자리표시 ORG-A~ORG-E를 쓴다. 코드는 git에서 빠지는
-- db/seed/.env.org-keys.psql(.gitignore의 .env.*)에 \set org_a <코드> 다섯 줄로 두고 이 파일보다 먼저 읽힌다.
-- 조직 이름도 선택 변수 org_a_name~org_e_name으로 넘기고, git에서 빠지는
-- db/seed/.env.org-names.psql(.gitignore의 .env.*)에 \set org_a_name '<이름>' 다섯 줄로 두고 함께 읽힌다:
--   psql ... -f db/seed/.env.org-keys.psql -f db/seed/.env.org-names.psql -f db/seed/dev_seed.sql
-- 이미 등록된 조직의 키와 이름은 명시한 값으로 바꾼다. 원장 이름이 '<옛 조직명> 첨부1 2026' 형식이면 함께 맞춘다.
-- 이름을 생략하면 새 조직에만 '조직A'~'조직E'를 쓴다.
--
-- 회차는 기본으로 1~12월 모두 미개시(NOT_OPENED)다(12/3 결정). 1월은 모든 첨부1 원장의 계획 기준선을 승인하면,
-- 다음 달은 앞 달을 마감하면 앱이 연다. 미개시·마감 회차에는 업로드할 수 없다(409).
-- 특정 달부터 시험하려면 -v open_month=2026-09-01처럼 넘긴다. 그 달은 OPEN, 앞 달은 CLOSED, 뒤 달은 미개시가 되고
-- 이미 넣은 DB도 그 상태로 맞춘다. 넘기지 않고 다시 실행하면 있는 회차의 상태는 건드리지 않는다.

\set ON_ERROR_STOP on
\if :{?org_a} \else \set org_a ORG-A \endif
\if :{?open_month} \else \set open_month '' \endif
\if :{?org_b} \else \set org_b ORG-B \endif
\if :{?org_c} \else \set org_c ORG-C \endif
\if :{?org_d} \else \set org_d ORG-D \endif
\if :{?org_e} \else \set org_e ORG-E \endif
\if :{?org_a_name} \else \set org_a_name '' \endif
\if :{?org_b_name} \else \set org_b_name '' \endif
\if :{?org_c_name} \else \set org_c_name '' \endif
\if :{?org_d_name} \else \set org_d_name '' \endif
\if :{?org_e_name} \else \set org_e_name '' \endif

BEGIN;

INSERT INTO app_users (app_user_oauth_subject, app_user_email, app_user_display_name, app_user_role)
VALUES ('dev-planner-1', 'planner1@example.com', '경영기획 1', 'PLANNER'),
       ('dev-planner-2', 'planner2@example.com', '경영기획 2', 'PLANNER'),
       ('dev-org-a', 'org-a@example.com', '조직A 담당', 'ORG_MEMBER'),
       ('dev-org-b', 'org-b@example.com', '조직B 담당', 'ORG_MEMBER'),
       ('dev-org-c', 'org-c@example.com', '조직C 담당', 'ORG_MEMBER'),
       ('dev-org-d', 'org-d@example.com', '조직D 담당', 'ORG_MEMBER'),
       ('dev-org-e', 'org-e@example.com', '조직E 담당', 'ORG_MEMBER')
ON CONFLICT (app_user_oauth_subject) DO NOTHING;

CREATE TEMP TABLE dev_orgs ON COMMIT DROP AS
SELECT *
FROM (VALUES ('ORG-A', :'org_a', '조직A', NULLIF(:'org_a_name', '')),
             ('ORG-B', :'org_b', '조직B', NULLIF(:'org_b_name', '')),
             ('ORG-C', :'org_c', '조직C', NULLIF(:'org_c_name', '')),
             ('ORG-D', :'org_d', '조직D', NULLIF(:'org_d_name', '')),
             ('ORG-E', :'org_e', '조직E', NULLIF(:'org_e_name', '')))
     AS m(placeholder, org_key, default_name, org_name);

UPDATE organizations o
SET organization_key = m.org_key, organization_updated_at = now(),
    organization_row_version = o.organization_row_version + 1
FROM dev_orgs m
WHERE o.organization_key = m.placeholder AND m.org_key <> m.placeholder
  AND NOT EXISTS (SELECT 1 FROM organizations k WHERE k.organization_key = m.org_key);

-- 조직 이름을 바꾸기 전에 '<옛 조직명> 첨부1 2026' 형식의 원장 이름을 새 조직 이름으로 맞춘다.
UPDATE ledgers l
SET ledger_name = m.org_name || ' 첨부1 2026', ledger_updated_at = now(),
    ledger_row_version = l.ledger_row_version + 1
FROM dev_orgs m
JOIN organizations o ON o.organization_key = m.org_key
JOIN templates t ON t.template_key = 'ATTACHMENT_1'
WHERE l.organization_id = o.organization_id
  AND l.template_id = t.template_id
  AND l.ledger_planning_year = 2026
  AND o.organization_name <> m.org_name
  AND l.ledger_name = o.organization_name || ' 첨부1 2026';

UPDATE organizations o
SET organization_name = m.org_name, organization_updated_at = now(),
    organization_row_version = o.organization_row_version + 1
FROM dev_orgs m
WHERE o.organization_key = m.org_key AND o.organization_name <> m.org_name;

INSERT INTO organizations (organization_key, organization_kind, organization_name)
SELECT org_key, 'TEAM', COALESCE(org_name, default_name) FROM dev_orgs
ON CONFLICT (organization_key) DO NOTHING;

INSERT INTO organization_members (organization_id, app_user_id, organization_member_responsibility)
SELECT o.organization_id, u.app_user_id, 'PRIMARY'
FROM (VALUES (:'org_a', 'dev-org-a'), (:'org_b', 'dev-org-b'), (:'org_c', 'dev-org-c'),
             (:'org_d', 'dev-org-d'), (:'org_e', 'dev-org-e')) AS m(org_key, subject)
JOIN organizations o ON o.organization_key = m.org_key
JOIN app_users u ON u.app_user_oauth_subject = m.subject
ON CONFLICT (organization_id, app_user_id) DO NOTHING;

INSERT INTO templates (template_key, template_name, template_subject_kind, template_workflow_scope)
VALUES ('ATTACHMENT_1', '첨부1 OpEx·매출', 'TEAM', 'FULL_REVIEW')
ON CONFLICT (template_key) DO NOTHING;

-- 업로드는 가장 최근 CONFIRMED 개정을 쓴다(API-UP-03). 넘긴 설정과 같은 개정이 없으면 다음 번호로 새 개정을 더한다.
-- 설정이 바뀐 뒤(11/18 줄 키 확정, GD-9) 다시 실행하면 새 개정이 생기고, 이미 올린 버전은 읽은 때의 개정을 그대로 가진다.
INSERT INTO template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                                template_revision_status, confirmed_by_app_user_id, template_revision_confirmed_at,
                                template_revision_gap_error_rules, created_by_app_user_id)
SELECT t.template_id,
       COALESCE((SELECT max(r.template_revision_revision_no) FROM template_revisions r
                 WHERE r.template_id = t.template_id), 0) + 1,
       :'layout'::jsonb, 'CONFIRMED', u.app_user_id, now(), '{}'::jsonb, u.app_user_id
FROM templates t
JOIN app_users u ON u.app_user_oauth_subject = 'dev-planner-1'
WHERE t.template_key = 'ATTACHMENT_1'
  AND NOT EXISTS (SELECT 1 FROM template_revisions r
                  WHERE r.template_id = t.template_id AND r.template_revision_mapping_rules = :'layout'::jsonb);

-- 합성 프로필 SYN-01: 금액 20,000천원 초과 OR 증감률 5% 초과. Ping 규칙은 기본값이 없어 비운다(Q-C2, D-10).
INSERT INTO gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_amount_threshold,
                          gap_policy_threshold_operator, gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
SELECT 1, 0.05, 20000, 'OR',
       '{"zero_baseline": {"rate": "skip", "amount": "apply"},
         "negative_baseline": {"rate": "skip", "amount": "apply"},
         "added_row": {"rate": "skip", "amount": "apply"},
         "removed_row": {"rate": "skip", "amount": "apply"},
         "sign_changed": {"rate": "record_only", "amount": "apply"},
         "operator_override_when_rate_skipped": "AMOUNT_ONLY"}'::jsonb,
       '{}'::jsonb, u.app_user_id
FROM app_users u
WHERE u.app_user_oauth_subject = 'dev-planner-1'
ON CONFLICT (gap_policy_revision_no) DO NOTHING;

INSERT INTO ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
SELECT o.organization_id, t.template_id, 2026, o.organization_name || ' 첨부1 2026'
FROM organizations o
JOIN templates t ON t.template_key = 'ATTACHMENT_1'
WHERE o.organization_key IN (:'org_a', :'org_b', :'org_c', :'org_d', :'org_e')
ON CONFLICT (organization_id, template_id, ledger_planning_year) DO NOTHING;

-- 첨부2 양식과 시연용 투자회사 원장(2026). 승인 흐름 없이 최신 적재를 연결 합산에 더한다(PARSE_ONLY, FR-M4-07).
\if :{?layout2}
INSERT INTO templates (template_key, template_name, template_subject_kind, template_workflow_scope)
VALUES ('ATTACHMENT_2', '첨부2 투자회사 Financial Target', 'COMPANY', 'PARSE_ONLY')
ON CONFLICT (template_key) DO NOTHING;

INSERT INTO template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                                template_revision_status, confirmed_by_app_user_id, template_revision_confirmed_at,
                                template_revision_gap_error_rules, created_by_app_user_id)
SELECT t.template_id, 1, :'layout2'::jsonb, 'CONFIRMED', u.app_user_id, now(), '{}'::jsonb, u.app_user_id
FROM templates t
JOIN app_users u ON u.app_user_oauth_subject = 'dev-planner-1'
WHERE t.template_key = 'ATTACHMENT_2'
ON CONFLICT (template_id, template_revision_revision_no) DO NOTHING;

INSERT INTO organizations (organization_key, organization_kind, organization_name)
VALUES ('SUB-A', 'COMPANY', '샘플투자회사A')
ON CONFLICT (organization_key) DO NOTHING;

INSERT INTO ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
SELECT o.organization_id, t.template_id, 2026, o.organization_name || ' 첨부2 2026'
FROM organizations o
JOIN templates t ON t.template_key = 'ATTACHMENT_2'
WHERE o.organization_key = 'SUB-A'
ON CONFLICT (organization_id, template_id, ledger_planning_year) DO NOTHING;
\endif

-- 첨부3 양식과 조직A의 첨부3 원장(2027 CapEx 경영계획). 승인 흐름 없이 업로드·적재·인식 결과까지만 쓴다(PARSE_ONLY, FR-E1-04).
\if :{?layout3}
INSERT INTO templates (template_key, template_name, template_subject_kind, template_workflow_scope)
VALUES ('ATTACHMENT_3', '첨부3 CapEx 경영계획', 'TEAM', 'PARSE_ONLY')
ON CONFLICT (template_key) DO NOTHING;

INSERT INTO template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                                template_revision_status, confirmed_by_app_user_id, template_revision_confirmed_at,
                                template_revision_gap_error_rules, created_by_app_user_id)
SELECT t.template_id, 1, :'layout3'::jsonb, 'CONFIRMED', u.app_user_id, now(), '{}'::jsonb, u.app_user_id
FROM templates t
JOIN app_users u ON u.app_user_oauth_subject = 'dev-planner-1'
WHERE t.template_key = 'ATTACHMENT_3'
ON CONFLICT (template_id, template_revision_revision_no) DO NOTHING;

INSERT INTO ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
SELECT o.organization_id, t.template_id, 2027, o.organization_name || ' 첨부3 2027'
FROM organizations o
JOIN templates t ON t.template_key = 'ATTACHMENT_3'
WHERE o.organization_key = :'org_a'
ON CONFLICT (organization_id, template_id, ledger_planning_year) DO NOTHING;
\endif

-- 2026년 1~12월 회차. 회차 월 = manifest의 기준월(그 달까지 실적이 채워진 파일을 받는 회차)이다.
-- S02 월별 파일은 각 기준월 회차에 귀속한다. 마감은 다음 달 10일 18:00(합성 가정).
-- 원장의 첫 파일(S02 1월)은 회차 없이 올려 승인한다. 원장의 첫 승인이 연초 계획 기준선이 된다.
-- 마감된 회차에는 마감 시각이 있어야 한다(V4 collection_cycles_closed_check).
INSERT INTO collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month, gap_policy_id,
                               collection_cycle_due_at, collection_cycle_status, collection_cycle_closed_at)
SELECT 2026, m::date, p.gap_policy_id,
       (m + INTERVAL '1 month' + INTERVAL '9 days' + INTERVAL '18 hours') AT TIME ZONE 'Asia/Seoul',
       CASE WHEN m::date < NULLIF(:'open_month', '')::date THEN 'CLOSED' WHEN m::date = NULLIF(:'open_month', '')::date THEN 'OPEN' ELSE 'NOT_OPENED' END,
       CASE WHEN m::date < NULLIF(:'open_month', '')::date THEN now() END
FROM generate_series(TIMESTAMP '2026-01-01', TIMESTAMP '2026-12-01', INTERVAL '1 month') AS m
JOIN gap_policies p ON p.gap_policy_revision_no = 1
ON CONFLICT (collection_cycle_planning_year, collection_cycle_collection_month) DO NOTHING;

-- 이미 넣은 DB에 open_month를 넘겨 다시 실행하면 그 달을 기준으로 상태를 맞춘다.
SELECT :'open_month' <> '' AS has_open_month \gset
\if :has_open_month
UPDATE collection_cycles c
SET collection_cycle_status = s.status,
    collection_cycle_closed_at = CASE WHEN s.status = 'CLOSED' THEN now() END,
    closed_by_app_user_id = NULL,
    collection_cycle_updated_at = now(),
    collection_cycle_row_version = c.collection_cycle_row_version + 1
FROM (SELECT collection_cycle_id,
             CASE WHEN collection_cycle_collection_month < NULLIF(:'open_month', '')::date THEN 'CLOSED' WHEN collection_cycle_collection_month = NULLIF(:'open_month', '')::date THEN 'OPEN' ELSE 'NOT_OPENED' END AS status
      FROM collection_cycles WHERE collection_cycle_planning_year = 2026) s
WHERE c.collection_cycle_id = s.collection_cycle_id AND c.collection_cycle_status <> s.status;
\endif

INSERT INTO cycle_targets (collection_cycle_id, ledger_id)
SELECT c.collection_cycle_id, l.ledger_id
FROM collection_cycles c
JOIN ledgers l ON l.ledger_planning_year = c.collection_cycle_planning_year
JOIN templates t ON t.template_id = l.template_id AND t.template_key = 'ATTACHMENT_1'
WHERE c.collection_cycle_planning_year = 2026
ON CONFLICT (collection_cycle_id, ledger_id) DO NOTHING;

COMMIT;

-- 개발용 X-User-Id 값과 업로드에 쓸 ID를 확인한다.
SELECT app_user_id, app_user_display_name, app_user_role FROM app_users
WHERE app_user_oauth_subject LIKE 'dev-%' ORDER BY app_user_id;
SELECT l.ledger_id, l.ledger_name, l.template_id, c.collection_cycle_collection_month, t.cycle_target_id
FROM ledgers l
LEFT JOIN cycle_targets t ON t.ledger_id = l.ledger_id
LEFT JOIN collection_cycles c ON c.collection_cycle_id = t.collection_cycle_id
ORDER BY l.ledger_id, c.collection_cycle_collection_month;
