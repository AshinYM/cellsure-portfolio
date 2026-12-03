-- 12/3 결정: 아직 열지 않은 달은 NOT_OPENED로 둔다. 1월은 모든 원장의 계획 기준선 승인 때,
-- 다음 달은 앞 달 마감 때 OPEN으로 바뀐다. 마감 시각 제약(closed_check)은 CLOSED만 보므로 그대로다.
ALTER TABLE collection_cycles DROP CONSTRAINT collection_cycles_status_check;
ALTER TABLE collection_cycles
    ADD CONSTRAINT collection_cycles_status_check
        CHECK (collection_cycle_status IN ('NOT_OPENED', 'OPEN', 'CLOSED'));
