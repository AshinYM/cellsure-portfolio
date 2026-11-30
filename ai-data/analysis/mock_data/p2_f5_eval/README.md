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

## F5 확인 세트 1회 실행 결과 기록 (`recorded_runs_f5_holdout.json`)
- **실행 기준 커밋:** `8311d94fa6d1b4ce30318c8de144a0aa1a0478e3` (PR `#458`, `gpt-4o`, `prompt_sha256: 26dc7b59ac6ca28e8b704b9e81919f7fe888cc62e81202e2e04f8e2bdb266077`)
- **결과:** **`17/18` (사전 고정 합격 기준 없음)** — `llm_calls_zero_ok: 1/1`, `leaf_count_exact_match: 17/18`, `subtotal_count_exact_match: 18/18`, 호출 17회 (`38,205` prompt / `2,316` completion 토큰, 추정 비용 `$0.118673`)
- **한계:** 확인 세트 제작자(담당 B)와 라벨링 구현자(담당 B)가 동일함 (`p2_f5_eval_holdout/` 원문은 실행 담당 A 미열람, 1회 소진 완료) / 담당 B는 1회 소진 후 원인 분석을 위해 F5-H16 1건(문장·정답)만 열람했고, `labeling.py` 수정은 이 열람 후에 이뤄짐 / H16 원인 수정 후 확인 세트 미재검증(개발 테스트로만 확인)
- **실패 1건 (`F5-H16`):** `labeling.py` 프롬프트가 명시 부호를 따르게 해서, `+15억 절감`처럼 부호와 방향 단어가 어긋나도 충돌로 차단하지 못함 (프롬프트 SHA 유지, H16 원인 수정 후 확인 세트 미재검증(개발 테스트로만 확인))
