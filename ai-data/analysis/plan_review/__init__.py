"""4.16.3(CELL-192) P3 차년도 계획 적정성 검증(`plan_review`) 패키지 공개 진입점.

1차 MVP는 100% Python(LLM 호출 0회)이며 유스케이스별 공개 함수 3개를 둔다
(P2 패키지의 "공개 함수 1개" 규칙과 다름, `AGENTS.md` 4장 1번):
`validate_plan_baseline`(PR 1), `evaluate_plan_red_flags`(PR 2), `simulate_plan_whatif`(PR 3).
"""
from plan_review.baseline import InsufficientHistoryError, validate_plan_baseline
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
    "evaluate_plan_red_flags",
    "simulate_plan_whatif",
    "validate_plan_baseline",
]
