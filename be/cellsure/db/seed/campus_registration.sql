-- 캠퍼스(공유 개발·시연) 환경 최초 등록(CELL-142, 세부 WBS 4.4). 로컬 개발 시드 dev_seed.sql과 별개다.
-- 조직 5곳, 첨부1·2·3 확정 양식 개정, 조직별 첨부1 원장(계획 연도 year, 기본 2026), 첫 갭 기준(SYN-01, 합성 검증용),
-- year-01~12 회차(모두 미개시 NOT_OPENED)와 제출 대상을 넣는다. 사용자 계정·역할 배정은 넣지 않는다.
-- Flyway 경로 밖에 두어 앱이 자동으로 적용하지 않는다.
--
-- 실행(be/cellsure에서, 마이그레이션을 마친 DB):
--   psql -h <호스트> -d <DB> \
--     -v planner_email=<Google로 로그인한 첫 경영기획 이메일> \
--     -v layout="$(cat src/main/resources/template-layouts/attachment1.json)" \
--     -v layout2="$(cat src/main/resources/template-layouts/attachment2.json)" \
--     -v layout3="$(cat src/main/resources/template-layouts/attachment3.json)" \
--     -f db/seed/.env.org-keys.psql -f db/seed/.env.org-names.psql -f db/seed/campus_registration.sql
--   다음 연도(예: 2027) 원장·회차·제출 대상은 같은 명령에 -v year=2027을 더한다. 이미 등록한 다른 연도는 건드리지 않는다.
--
-- - 양식 개정 작성·확인자와 갭 기준 설정자는 planner_email의 활성 경영기획 계정이다. 없거나 둘 이상이면 전체가 실패한다
-- - 조직 키는 git에서 빠지는 db/seed/.env.org-keys.psql(.gitignore의 .env.*)에 \set org_a <코드> ~ \set org_e <코드>로 둔다.
--   파일 없이 실행하면 자리표시 ORG-A~ORG-E를 쓰고, 나중에 키와 함께 다시 실행하면 자리표시 키를 그 키로 바꾼다
-- - 조직 이름은 선택 변수 org_a_name~org_e_name으로 받으며 git에서 빠지는 db/seed/.env.org-names.psql(.gitignore의 .env.*)에서 읽는다.
--   이름을 생략하면 새 조직에만 '조직A'~'조직E'를 쓴다. 이름을 지정하면 기존 조직과
--   '<옛 조직명> 첨부1 <year>' 형식의 원장 이름도 새 이름으로 맞춘다.
-- - 다시 실행해도 결과가 같다. 기존 고유 제약(조직 키, 양식 키, 양식 개정 번호, 원장, 회차 연월, 제출 대상)으로 건너뛴다
-- - 회차 상태는 새로 만들 때만 정한다. 이미 있는 회차는 열고 닫지 않는다(dev_seed.sql과 다르다)
-- - 갭 기준이 하나라도 있으면 새로 넣지 않는다. 회차는 그때의 최신 갭 기준 개정에 건다
-- - 끝에서 등록 결과를 확인하고, 하나라도 빠졌으면 전체를 되돌린다(ON_ERROR_STOP, 한 트랜잭션)

\set ON_ERROR_STOP on
\if :{?year} \else \set year 2026 \endif
\if :{?org_a} \else \set org_a ORG-A \endif
\if :{?org_b} \else \set org_b ORG-B \endif
\if :{?org_c} \else \set org_c ORG-C \endif
\if :{?org_d} \else \set org_d ORG-D \endif
\if :{?org_e} \else \set org_e ORG-E \endif
\if :{?org_a_name} \else \set org_a_name '' \endif
\if :{?org_b_name} \else \set org_b_name '' \endif
\if :{?org_c_name} \else \set org_c_name '' \endif
\if :{?org_d_name} \else \set org_d_name '' \endif
\if :{?org_e_name} \else \set org_e_name '' \endif
\if :{?planner_email} \else \warn 'planner_email 변수가 필요합니다(-v planner_email=...).' \endif
\if :{?layout} \else \warn 'layout 변수(첨부1 양식 설정)가 필요합니다.' \endif
\if :{?layout2} \else \warn 'layout2 변수(첨부2 양식 설정)가 필요합니다.' \endif
\if :{?layout3} \else \warn 'layout3 변수(첨부3 양식 설정)가 필요합니다.' \endif

BEGIN;

CREATE TEMP TABLE campus_planner ON COMMIT DROP AS
SELECT app_user_id
FROM app_users
WHERE lower(app_user_email) = lower(btrim(:'planner_email'))
  AND app_user_role = 'PLANNER' AND app_user_active;

DO $$
BEGIN
    IF (SELECT count(*) FROM campus_planner) <> 1 THEN
        RAISE EXCEPTION '첫 경영기획 계정을 하나로 찾지 못했습니다. Google로 먼저 로그인했는지, planner_email이 맞는지 확인하세요.';
    END IF;
END $$;

CREATE TEMP TABLE campus_orgs ON COMMIT DROP AS
SELECT *
FROM (VALUES ('ORG-A', :'org_a', '조직A', NULLIF(:'org_a_name', '')),
             ('ORG-B', :'org_b', '조직B', NULLIF(:'org_b_name', '')),
             ('ORG-C', :'org_c', '조직C', NULLIF(:'org_c_name', '')),
             ('ORG-D', :'org_d', '조직D', NULLIF(:'org_d_name', '')),
             ('ORG-E', :'org_e', '조직E', NULLIF(:'org_e_name', '')))
     AS m(placeholder, org_key, default_name, org_name);

CREATE TEMP TABLE campus_templates ON COMMIT DROP AS
SELECT *
FROM (VALUES ('ATTACHMENT_1', '첨부1 OpEx·매출', 'TEAM', 'FULL_REVIEW', :'layout'::jsonb),
             ('ATTACHMENT_2', '첨부2 투자회사 Financial Target', 'COMPANY', 'PARSE_ONLY', :'layout2'::jsonb),
             ('ATTACHMENT_3', '첨부3 CapEx 경영계획', 'TEAM', 'PARSE_ONLY', :'layout3'::jsonb))
     AS m(template_key, template_name, subject_kind, workflow_scope, layout);

-- 자리표시로 먼저 등록한 뒤 실제 키로 다시 실행하면 조직을 새로 만들지 않고 키만 바꾼다.
UPDATE organizations o
SET organization_key = m.org_key, organization_updated_at = now(),
    organization_row_version = o.organization_row_version + 1
FROM campus_orgs m
WHERE o.organization_key = m.placeholder AND m.org_key <> m.placeholder
  AND NOT EXISTS (SELECT 1 FROM organizations k WHERE k.organization_key = m.org_key);

-- 조직 이름을 바꾸기 전에 '<옛 조직명> 첨부1 <year>' 형식의 원장 이름을 새 조직 이름으로 맞춘다.
UPDATE ledgers l
SET ledger_name = m.org_name || ' 첨부1 ' || :year, ledger_updated_at = now(),
    ledger_row_version = l.ledger_row_version + 1
FROM campus_orgs m
JOIN organizations o ON o.organization_key = m.org_key
JOIN templates t ON t.template_key = 'ATTACHMENT_1'
WHERE l.organization_id = o.organization_id
  AND l.template_id = t.template_id
  AND l.ledger_planning_year = :year
  AND o.organization_name <> m.org_name
  AND l.ledger_name = o.organization_name || ' 첨부1 ' || :year;

UPDATE organizations o
SET organization_name = m.org_name, organization_updated_at = now(),
    organization_row_version = o.organization_row_version + 1
FROM campus_orgs m
WHERE o.organization_key = m.org_key AND o.organization_name <> m.org_name;

INSERT INTO organizations (organization_key, organization_kind, organization_name)
SELECT org_key, 'TEAM', COALESCE(org_name, default_name) FROM campus_orgs
ON CONFLICT (organization_key) DO NOTHING;

INSERT INTO templates (template_key, template_name, template_subject_kind, template_workflow_scope)
SELECT template_key, template_name, subject_kind, workflow_scope FROM campus_templates
ON CONFLICT (template_key) DO NOTHING;

INSERT INTO template_revisions (template_id, template_revision_revision_no, template_revision_mapping_rules,
                                template_revision_status, confirmed_by_app_user_id, template_revision_confirmed_at,
                                template_revision_gap_error_rules, created_by_app_user_id)
SELECT t.template_id, 1, c.layout, 'CONFIRMED', p.app_user_id, now(), '{}'::jsonb, p.app_user_id
FROM campus_templates c
JOIN templates t ON t.template_key = c.template_key
CROSS JOIN campus_planner p
ON CONFLICT (template_id, template_revision_revision_no) DO NOTHING;

-- 합성 프로필 SYN-01(ai-data/threshold_profile.json): 금액 20,000천원 초과 OR 증감률 5% 초과.
-- 갭 기준 표에 설명 열이 없어 예외 규칙 JSON에 프로필과 "합성 검증용"을 적는다(하위 구조 D-18 미결, 코드는 읽지 않음).
INSERT INTO gap_policies (gap_policy_revision_no, gap_policy_rate_threshold, gap_policy_amount_threshold,
                          gap_policy_threshold_operator, gap_policy_exception_rules, gap_policy_ping_rules, app_user_id)
SELECT 1, 0.05, 20000, 'OR',
       '{"profile": "SYN-01", "profile_note": "합성 검증용",
         "zero_baseline": {"rate": "skip", "amount": "apply"},
         "negative_baseline": {"rate": "skip", "amount": "apply"},
         "added_row": {"rate": "skip", "amount": "apply"},
         "removed_row": {"rate": "skip", "amount": "apply"},
         "sign_changed": {"rate": "record_only", "amount": "apply"},
         "operator_override_when_rate_skipped": "AMOUNT_ONLY"}'::jsonb,
       '{}'::jsonb, p.app_user_id
FROM campus_planner p
WHERE NOT EXISTS (SELECT 1 FROM gap_policies);

INSERT INTO ledgers (organization_id, template_id, ledger_planning_year, ledger_name)
SELECT o.organization_id, t.template_id, :year, o.organization_name || ' 첨부1 ' || :year
FROM campus_orgs m
JOIN organizations o ON o.organization_key = m.org_key
JOIN templates t ON t.template_key = 'ATTACHMENT_1'
ON CONFLICT (organization_id, template_id, ledger_planning_year) DO NOTHING;

-- 회차 월 = 그 달까지 실적이 채워진 파일을 받는 회차. 마감은 다음 달 10일 18:00(KST).
-- 12/3 결정: 1월부터 시연한다. 모두 미개시로 넣고, 1월은 모든 원장의 계획 기준선 승인 때,
-- 다음 달은 앞 달 마감 때 앱이 연다(미개시·마감 회차에는 업로드 불가). 이미 있는 회차는 건드리지 않는다.
INSERT INTO collection_cycles (collection_cycle_planning_year, collection_cycle_collection_month, gap_policy_id,
                               collection_cycle_due_at, collection_cycle_status, collection_cycle_closed_at)
SELECT :year, m::date,
       (SELECT gap_policy_id FROM gap_policies ORDER BY gap_policy_revision_no DESC LIMIT 1),
       (m + INTERVAL '1 month' + INTERVAL '9 days' + INTERVAL '18 hours') AT TIME ZONE 'Asia/Seoul',
       'NOT_OPENED', NULL
FROM generate_series(make_date(:year, 1, 1)::timestamp, make_date(:year, 12, 1)::timestamp, INTERVAL '1 month') AS m
ON CONFLICT (collection_cycle_planning_year, collection_cycle_collection_month) DO NOTHING;

INSERT INTO cycle_targets (collection_cycle_id, ledger_id)
SELECT c.collection_cycle_id, l.ledger_id
FROM collection_cycles c
CROSS JOIN campus_orgs m
JOIN organizations o ON o.organization_key = m.org_key
JOIN templates t ON t.template_key = 'ATTACHMENT_1'
JOIN ledgers l ON l.organization_id = o.organization_id AND l.template_id = t.template_id
              AND l.ledger_planning_year = :year
WHERE c.collection_cycle_planning_year = :year
ON CONFLICT (collection_cycle_id, ledger_id) DO NOTHING;

-- 등록 결과 확인. 하나라도 빠졌으면 전체를 되돌린다. psql 변수는 $$ 안에서 바뀌지 않아 트랜잭션 설정으로 넘긴다.
SELECT set_config('cellsure.registration_year', :'year', true);
DO $$
DECLARE
    missing text[] := ARRAY[]::text[];
    y integer := current_setting('cellsure.registration_year')::integer;
BEGIN
    IF (SELECT count(*) FROM campus_orgs m JOIN organizations o ON o.organization_key = m.org_key) <> 5 THEN
        missing := array_append(missing, '조직 5곳');
    END IF;
    IF (SELECT count(DISTINCT t.template_key) FROM campus_templates c
        JOIN templates t ON t.template_key = c.template_key
        JOIN template_revisions r ON r.template_id = t.template_id AND r.template_revision_status = 'CONFIRMED') <> 3 THEN
        missing := array_append(missing, '첨부1·2·3 확정 양식 개정');
    END IF;
    IF (SELECT count(*) FROM campus_orgs m
        JOIN organizations o ON o.organization_key = m.org_key
        JOIN templates t ON t.template_key = 'ATTACHMENT_1'
        JOIN ledgers l ON l.organization_id = o.organization_id AND l.template_id = t.template_id
                      AND l.ledger_planning_year = y) <> 5 THEN
        missing := array_append(missing, '첨부1 원장 5개(' || y || ')');
    END IF;
    IF NOT EXISTS (SELECT 1 FROM gap_policies) THEN
        missing := array_append(missing, '갭 기준');
    END IF;
    IF (SELECT count(*) FROM collection_cycles WHERE collection_cycle_planning_year = y) <> 12 THEN
        missing := array_append(missing, y || ' 회차 12개');
    END IF;
    IF (SELECT count(*) FROM cycle_targets ct
        JOIN collection_cycles c ON c.collection_cycle_id = ct.collection_cycle_id
        JOIN ledgers l ON l.ledger_id = ct.ledger_id
        JOIN organizations o ON o.organization_id = l.organization_id
        JOIN campus_orgs m ON m.org_key = o.organization_key
        JOIN templates t ON t.template_id = l.template_id AND t.template_key = 'ATTACHMENT_1'
        WHERE c.collection_cycle_planning_year = y AND l.ledger_planning_year = y) <> 60 THEN
        missing := array_append(missing, '제출 대상 60개(회차 12 × 원장 5)');
    END IF;
    IF cardinality(missing) > 0 THEN
        RAISE EXCEPTION '등록 결과가 맞지 않아 되돌립니다: %', array_to_string(missing, ', ');
    END IF;
END $$;

COMMIT;

-- 등록 결과 요약
SELECT 'organizations' AS 대상, count(*) AS 건수 FROM organizations
UNION ALL SELECT 'template_revisions(CONFIRMED)', count(*) FROM template_revisions WHERE template_revision_status = 'CONFIRMED'
UNION ALL SELECT 'ledgers(' || :year || ')', count(*) FROM ledgers WHERE ledger_planning_year = :year
UNION ALL SELECT 'gap_policies', count(*) FROM gap_policies
UNION ALL SELECT 'collection_cycles(' || :year || ')', count(*) FROM collection_cycles WHERE collection_cycle_planning_year = :year
UNION ALL SELECT 'collection_cycles(OPEN)', count(*) FROM collection_cycles WHERE collection_cycle_status = 'OPEN'
UNION ALL SELECT 'collection_cycles(NOT_OPENED)', count(*) FROM collection_cycles WHERE collection_cycle_status = 'NOT_OPENED'
UNION ALL SELECT 'cycle_targets', count(*) FROM cycle_targets;
