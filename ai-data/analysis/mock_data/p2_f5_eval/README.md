# P2 F5 개발 세트 (`mock_data/p2_f5_eval/`)

- **제작:** 담당 A (`AGENTS.md` 4장 4번 — 개발 세트는 기능 구현자가 제작, 100% 합성 데이터, 현업 원본·실명 없음)
- **목적:** `reconcile/amount_reconciler.py`의 5종 상태 판정(`MATCHED`, `UNDER_EXPLAINED`, `OVER_EXPLAINED`, `SIGN_MISMATCH`, `NO_AMOUNT_MENTIONED`), 소계·`NEUTRAL` 제외, 범위 구간 일치·최근접 경계 잔액, 중요성 허용 오차 플래그 분리, 거절 사유·비율 참고 전달, 다중 셀 분기·상쇄를 오프라인(LLM 0회)으로 회귀 검증합니다.
- **구성:** `cases.json` 14건 (`F5-DEV-01` ~ `F5-DEV-14`) — 담당 B가 만든 확인 세트(`mock_data/p2_f5_eval_holdout/`)와는 완전히 독립입니다.
- **중요성 하한(의도된 동작):** 허용 오차는 `max(|갭|×10%, 5천만원)`이므로 갭 5억 이하에서는 미소명 잔액이 5천만원 이하일 때 `within_materiality_tolerance=True`로 보완 질문만 억제하며, 정합 상태(`UNDER_EXPLAINED`/`OVER_EXPLAINED`)는 그대로 유지합니다.

## 입력 계약 (11/29 담당 B 합의 완료)
- a. 마스킹이 거절한 항목은 `items`에 넣지 않고 `MaskingResult.unit_rejections`에서 진입점이 `unit_check_rejections`로 넘긴다.
- b. 비율은 `PercentReferenceItem` 한 곳으로만 넘긴다(`items`에는 `unit=PERCENT` 항목 미포함).
- c. `has_approximate_item`은 항목의 `is_approximate`만 본다(범위 항목은 파서·마스킹에서 `is_approximate=True`).
- d. 자식 없는 단독 변동액은 `is_duplicate_or_subtotal=False`가 원칙이며, 비교 기준 금액(`NEUTRAL`)·소계만 남아 합산 대상(leaf)이 0건이면 `NO_AMOUNT_MENTIONED`로 판정한다(`AGENTS.md` 4장 3번).
- e. `MISSING_RECOVERY_MONTH`(`회수시점_누락_이연`) 면제는 정산기가 `raw_text`에 대해 `gates.evaluate_reversal_gate(raw_text).exempt_missing_recovery_month`로 처리한다.
