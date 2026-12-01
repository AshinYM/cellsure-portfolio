-- 받는 사람용 알림함(12/1 PM 결정: 조직별 방, 읽기 전용, 로그인 때 모달).
-- 알림 행은 받는 사람(organization_member)마다 따로 있어서 행마다 읽은 시각 하나면 된다.
-- 발송 흐름(PENDING → AX 중계, 중복 방지 키)과 notification_row_version은 건드리지 않는다.
ALTER TABLE notifications ADD COLUMN notification_read_at timestamptz;

-- 알림함은 내 배정(organization_member_id)으로 찾는다
CREATE INDEX ON notifications (organization_member_id, notification_scheduled_at DESC)
    WHERE organization_member_id IS NOT NULL;
