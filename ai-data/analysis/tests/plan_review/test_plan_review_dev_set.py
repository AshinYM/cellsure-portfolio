"""4.16.3(CELL-192) P3 합성 개발셋(`mock_data/p3_plan_review_dev/`) 종단 검증 (오프라인·LLM 0회)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from plan_review import PlanDepartment, WhatIfAdjustment, evaluate_plan_red_flags, simulate_plan_whatif

DEV_DIR = Path(__file__).resolve().parents[2] / "mock_data" / "p3_plan_review_dev"
DEPARTMENTS = [PlanDepartment.model_validate(d) for d in json.loads((DEV_DIR / "departments.json").read_text(encoding="utf-8"))]
SCENARIO_FILE = json.loads((DEV_DIR / "scenarios.json").read_text(encoding="utf-8"))
SCENARIOS = SCENARIO_FILE["scenarios"]


def _refs(flags) -> list[list]:
    return [[f.code.value, f.account_code] for f in flags]


def test_개발셋_이력은_계획_연도_직전_12월로_끝난다():
    ends = {a.history[-1][0] for d in DEPARTMENTS for a in d.accounts}
    assert ends == {f"{SCENARIO_FILE['plan_year'] - 1}-12"}


@pytest.mark.parametrize("department", DEPARTMENTS, ids=lambda d: d.department_id)
def test_원안_Red_Flags가_기대와_같다(department):
    result = evaluate_plan_red_flags(department.accounts, basis_types=department.basis_types)
    assert _refs(result.findings) == SCENARIO_FILE["expect_initial_flags"][department.department_id]
    assert not any(n.code.value == "RF-10_NO_FACT_BASIS" for n in result.not_evaluated)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["scenario_id"])
def test_시나리오가_목표_RF를_해소하고_기대_결과와_같다(scenario):
    adjustments = [WhatIfAdjustment.model_validate({k: v for k, v in a.items() if k != "note"}) for a in scenario["adjustments"]]
    result = simulate_plan_whatif(DEPARTMENTS, adjustments)
    resolved = {code for d in result.departments for code, _ in _refs(d.resolved_flags)}
    assert set(scenario["target_flags"]) <= resolved
    assert result.skipped == ()
    assert result.company.original_operating_profit == scenario["expect_operating_profit"]["original"]
    assert result.company.simulated_operating_profit == scenario["expect_operating_profit"]["simulated"]
    for impact in result.departments:
        expected = scenario["expect_departments"][impact.department_id]
        assert (_refs(impact.resolved_flags), _refs(impact.introduced_flags)) == (expected["resolved"], expected["introduced"])
