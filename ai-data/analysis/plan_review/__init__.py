"""4.16.3(CELL-192) P3 차년도 계획 적정성 검증(`plan_review`) 패키지 공개 진입점.

1차 MVP 3개 함수(`validate_plan_baseline`, `evaluate_plan_red_flags`, `simulate_plan_whatif`)는
100% Python(LLM 호출 0회)이며, 2차 선택 어댑터 `classify_plan_bases`만 `basis_classifier.py`에서
`llm_client`를 사용한다(`AGENTS.md` 4장 1·3번).
"""
from plan_review.baseline import InsufficientHistoryError, validate_plan_baseline
from plan_review.basis_classifier import basis_prompt_sha256, classify_plan_bases
from plan_review.red_flags import evaluate_plan_red_flags
from plan_review.whatif import simulate_plan_whatif
from plan_review.schemas import (
    AccountRedFlagResult,
    BasisType,
    MonthlyBaseline,
    NotEvaluatedReason,
    PlanBaselineModel,
    PlanBaselineResult,
    PlanDepartment,
    PlanRedFlagResult,
    PlanReviewAccount,
    PlanWhatIfResult,
    RedFlagCode,
    RedFlagEvidence,
    RedFlagFinding,
    RedFlagMetric,
    RedFlagNotEvaluated,
    RedFlagRef,
    WhatIfAccountPlan,
    WhatIfAction,
    WhatIfAdjustment,
    WhatIfDepartmentImpact,
    WhatIfSkip,
    WhatIfTotals,
)

__all__ = [
    "AccountRedFlagResult",
    "BasisType",
    "InsufficientHistoryError",
    "MonthlyBaseline",
    "NotEvaluatedReason",
    "PlanBaselineModel",
    "PlanBaselineResult",
    "PlanDepartment",
    "PlanRedFlagResult",
    "PlanReviewAccount",
    "PlanWhatIfResult",
    "RedFlagCode",
    "RedFlagEvidence",
    "RedFlagFinding",
    "RedFlagMetric",
    "RedFlagNotEvaluated",
    "RedFlagRef",
    "WhatIfAccountPlan",
    "WhatIfAction",
    "WhatIfAdjustment",
    "WhatIfDepartmentImpact",
    "WhatIfSkip",
    "WhatIfTotals",
    "basis_prompt_sha256",
    "classify_plan_bases",
    "evaluate_plan_red_flags",
    "simulate_plan_whatif",
    "validate_plan_baseline",
]
