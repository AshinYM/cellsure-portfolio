-- CELL-133: 첫 Google 로그인 계정은 역할 없이 만든다(API-AUTH-02 "로그인으로 역할·조직 권한을 자동 부여하지 않음").
-- 역할 값은 ORG_MEMBER, PLANNER, UNASSIGNED(역할 미지정)이며 새 계정의 기본값은 UNASSIGNED다.
ALTER TABLE app_users ALTER COLUMN app_user_role SET DEFAULT 'UNASSIGNED';
