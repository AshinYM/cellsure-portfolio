-- 사용자 권한 중복 지정 정리 대상 조회(UI-02, FR-M8-02, FN-SY-01). 읽기만 한다.
-- 정·부 자리로 세는 사람은 활성 사용자이고 역할이 ORG_MEMBER인 사람의 활성 배정이다(경영기획 배정은 세지 않는다).
-- 결과는 1(조직별 자리 중복)과 2(사용자별 복수 조직 배정)로 나눠 본다. 유지할 담당자가 확정된 뒤 정리하며,
-- 이 파일이나 서버가 자동으로 한 사람을 골라 해제하지 않는다.
-- 실행: psql -v ON_ERROR_STOP=1 -c "set default_transaction_read_only=on" -f find_duplicates.sql

\echo '1. 같은 조직의 같은 책임 자리(정 또는 부)에 활성 담당자가 2명 이상'
WITH counted AS (
    SELECT m.organization_id, m.organization_member_responsibility AS responsibility, m.app_user_id,
           m.organization_member_id, m.organization_member_assigned_at, m.organization_member_updated_at
    FROM organization_members m
    JOIN app_users u ON u.app_user_id = m.app_user_id
    WHERE m.organization_member_active AND u.app_user_active AND u.app_user_role = 'ORG_MEMBER'
)
SELECT o.organization_id, o.organization_name, c.responsibility, c.app_user_id, u.app_user_display_name,
       u.app_user_email, c.organization_member_id, c.organization_member_assigned_at, c.organization_member_updated_at
FROM counted c
JOIN organizations o ON o.organization_id = c.organization_id
JOIN app_users u ON u.app_user_id = c.app_user_id
WHERE (c.organization_id, c.responsibility) IN (
    SELECT organization_id, responsibility FROM counted GROUP BY 1, 2 HAVING count(*) > 1)
ORDER BY o.organization_id, c.responsibility, c.organization_member_assigned_at;

\echo '2. 활성 담당 조직이 2곳 이상인 조직 담당자'
SELECT u.app_user_id, u.app_user_display_name, u.app_user_email, m.organization_id, o.organization_name,
       m.organization_member_responsibility, m.organization_member_id, m.organization_member_assigned_at
FROM organization_members m
JOIN app_users u ON u.app_user_id = m.app_user_id
JOIN organizations o ON o.organization_id = m.organization_id
WHERE m.organization_member_active AND u.app_user_active AND u.app_user_role = 'ORG_MEMBER'
  AND m.app_user_id IN (
    SELECT m2.app_user_id FROM organization_members m2 WHERE m2.organization_member_active
    GROUP BY 1 HAVING count(*) > 1)
ORDER BY u.app_user_id, m.organization_member_assigned_at;
