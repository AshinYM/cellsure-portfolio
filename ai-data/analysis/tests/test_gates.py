"""P2 공용 어휘 게이트(`gates.py`) 단위 테스트."""
from __future__ import annotations

import ast
from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import time

import pytest

from gates import (
    ACCRUAL_ACTION_RE,
    ReversalGateDecision,
    evaluate_reversal_gate,
    has_negated_action,
    is_prior_month_accrual_trueup,
)

ANALYSIS_DIR = Path(__file__).resolve().parents[1]


def test_gates_has_no_internal_analysis_imports() -> None:
    """AGENTS.md 4장 3번: gates.py는 다른 분석 모듈이나 외부 SDK를 import하지 않는다."""
    source = (ANALYSIS_DIR / "gates.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])

    stdlib_names = getattr(sys, "stdlib_module_names", None)
    if stdlib_names is not None:
        non_stdlib = imported - stdlib_names
        assert not non_stdlib, f"gates.py에 비표준 모듈 import가 포함됨: {sorted(non_stdlib)}"

    forbidden_internal = {
        "contracts",
        "llm_client",
        "data_adapter",
        "vector_store",
        "reconcile",
        "audit",
        "annual_plan",
        "report_r_builder",
        "report_r_prime_builder",
        "openai",
    }
    assert imported.isdisjoint(forbidden_internal)


def test_evaluate_reversal_gate_under_50_lines() -> None:
    """evaluate_reversal_gate 함수는 가독성을 위해 50줄 미만으로 유지한다."""
    source = (ANALYSIS_DIR / "gates.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    func = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == "evaluate_reversal_gate"
    )
    assert func.end_lineno is not None
    line_count = func.end_lineno - func.lineno + 1
    assert line_count < 50, f"evaluate_reversal_gate가 {line_count}줄입니다(50줄 미만 필요)"


@pytest.mark.parametrize(
    "text",
    [
        "하자보증충당부채 환입 5억으로 판관비 감소",
        "판매보증 충당금 조정 반영",
        "복구충당부채 재산정으로 비용 증가",
        "소송충당부채 환입 3억 반영",
        "퇴직급여충당부채 평가 조정",
        "장기미지급비용 계상 반영",
        "우발부채 해소로 영업외수익 발생",
        "온실가스 배출권 충당부채 정산",
        "유형자산 손상차손 12억 인식",
        "영업권 손상 평가 반영",
        "대손충당금 환입 4억 발생",
        "재고자산 평가손실 6억 반영",
        "자산처분손실 발생으로 비용 증가",
        "투자주식 처분 이익 반영",
        "전기오류 수정으로 비용 재분류",
        "과거연도 결산 조정 반영",
        "전년도 추정 충당금 환입 8억 반영",
        "전년 추정 충당금 환입 5억 반영",
        "장기미지급비용 정산 반영으로 비용 감소",
        "장기 미지급비용 환입 5억 반영",
        "전년말 추정 비용 정산 차액 반영",
        "전년기 세무조정 환급 반영",
        "경정청구 환급금 수령",
        "세무조사 추징금 10억 납부",
        "공정위 과징금 7억 부과",
        "노사 합의금 5억 지급",
        "희망퇴직 위로금 지급으로 인건비 상승",
        "공장폐쇄 관련 비용 계상",
        "일회성 회계조정으로 3억 변동",
    ],
)
def test_tier1a_oneoff_exclusion_hard_blocks(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.ONEOFF_EXCLUDED
    assert result.exempt_missing_recovery_month is False
    assert result.trigger_phantom_reversal_audit is False
    assert result.requires_mixed_accounting_review is False
    assert result.matched_tier is None
    assert len(result.oneoff_exclusion_matches) >= 1
    assert is_prior_month_accrual_trueup(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "충당금 신규 설정 4억으로 판관비 증가",
        "충당부채 일괄 계상 반영",
        "신규 충당부채 적립 3억",
        "추가 충당금 반영으로 영업이익 감소",
        "월말 추정 충당금 신규 설정 반영",
    ],
)
def test_tier1b_new_provision_only_excluded(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.NEW_PROVISION_EXCLUDED
    assert result.exempt_missing_recovery_month is False
    assert result.trigger_phantom_reversal_audit is False
    assert result.requires_mixed_accounting_review is False
    assert result.matched_tier is None
    assert len(result.new_provision_matches) >= 1


@pytest.mark.parametrize(
    "text",
    [
        "미지급비용 역분개 3억으로 판관비 감소",
        "미지급 비용 역 기표 반영",
        "미지급비용 환입 2억 발생",
        "미지급비용 정산 차액 반영",
        "전월 미지급비용 정산 후 당월 비용 감소",
        "미지급비용 대체 처리 완료",
        "전월 추정치 역분개 4억 반영",
        "전월 추정액 환입으로 비용 절감",
        "전월 추정분 정산 완료",
        "전월 추정 비용 취소로 2억 감소",
        "전월 추정 충당금 차액 반영",
        "가결산 추정 역분개 반영",
        "가결산 환입 1.5억 발생",
        "가결산 정산 차액 반영",
        "과대추정분 환입으로 비용 축소",
        "과소추정액 정산으로 비용 증가",
        "초과추정 조정 2억 반영",
        "추정 대 실적 차액 3억 반영",
        "추정 대 실적 정산 완료",
    ],
)
def test_tier2_direct_accrual_trueup(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert result.matched_tier == 2
    assert result.exempt_missing_recovery_month is True
    assert result.trigger_phantom_reversal_audit is True
    assert result.requires_mixed_accounting_review is False
    assert len(result.direct_trueup_matches) >= 1
    assert is_prior_month_accrual_trueup(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "직전월 미청구 비용 3억이 당월 인보이스 정산됨",
        "월말 미확정 비용에 대해 확정 정산 반영",
        "전분기 말 추정 계상액 자동 역분개 처리",
        "전월 과대 계상분 상계 처리로 판관비 감소",
        "월 마감 추정액과 실제 청구액 간 추정 차이 반영",
        "전월분 비용 취소분개 반영 완료",
        "추정 반영 금액에 대한 정산 대사 결과 반영",
        "미지급 비용 항목의 직접 대체 처리",
        "전월 추정 비용을 당월에 역분개하여 정산했습니다",
        "전월 추정치 대비 실적 정산 반영",
        "전월 추정치 확인하고 역분개 완료",
    ],
)
def test_tier3_temporal_and_action_cooccurrence(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert result.matched_tier == 3
    assert result.exempt_missing_recovery_month is True
    assert result.trigger_phantom_reversal_audit is True
    assert result.requires_mixed_accounting_review is False
    assert len(result.temporal_or_est_matches) >= 1
    assert len(result.action_matches) >= 1
    assert is_prior_month_accrual_trueup(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "신규 프로모션 집행으로 마케팅비 15억 증가",
        "전월 대비 매출 10억 감소",
        "월말 기준 인력 채용 확대로 인건비 상승",
        "가결산 기준 판관비 집행 증가",
        "거래처 대금 정산 완료",
        "계약 보증금 환입 처리",
        "미수금 상계 처리 완료",
        # ① 전월 대비 제외 + Tier 3 같은 절/거리 제한 검증
        "전월 대비 판관비 증가 및 거래처 대금 정산 완료",
        "전월대비 매출 감소 후 거래처 대금 정산 완료",
        "직전월 대비 인건비 상승으로 거래처 대금 정산 완료",
        "전월말 대비 비용 증가, 거래처 대금 정산 완료",
        "전월보다 비용 증가로 거래처 대금 정산 완료",
        "전월과 비교해 매출 감소로 거래처 대금 정산 완료",
        "전분기와 비교해 비용 상승으로 거래처 대금 정산 완료",
        "전월에 비해 판관비 상승으로 거래처 대금 정산 완료",
        "전월말보다 비용 증가로 거래처 대금 정산 완료",
        "월말 프로모션 집행으로 비용 증가, 거래처 대금 정산 완료",
        "월말 프로모션 집행으로 판관비와 물류비와 외주용역비와 일반경비가 전반적으로 확대되어 거래처 대금 정산 완료",
        # 리뷰 반영: 시점 앵커(월말·전월) + 일반 정산 오탐 차단
        "월말 대리점 정산금 지급으로 판촉비 증가",
        "월말 정산 완료",
        "협력사 정산 기준 변경으로 월말 인건비 증가",
        "전월 대리점 정산금 지급으로 판촉비 증가",
        # 1~2어절 끼임 비교 표현 + 과거형/역접 절 경계 + 전년 동월 무영향
        "전월 실적 대비 비용 상승으로 계약금 환입 완료",
        "월말 프로모션이 증가했고 계약금 환입 완료",
        "월말 매출이 감소했으며 계약금 환입 처리",
        "월말 비용이 늘었지만 계약금 환입 처리",
        "전년 동월 대비 매출 증가",
        # 의도된 보수적 동작 고정: '미지급+비목명' 변형은 이번 PR에서 앵커 확장하지 않음
        "월말 미지급 광고비 정산으로 비용 감소",
    ],
)
def test_not_applicable_cases(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.NOT_APPLICABLE
    assert result.matched_tier is None
    assert result.exempt_missing_recovery_month is False
    assert result.trigger_phantom_reversal_audit is False
    assert result.requires_mixed_accounting_review is False
    assert is_prior_month_accrual_trueup(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "전월 추정치 역분개 없음",
        "미지급비용 환입 미발생으로 변동 없음",
        "전월 추정액 정산하지 않음",
        "가결산 추정치 정산 검토 중",
        "전월 미지급비용 환입 예정",
        "추정 대 실적 정산은 아니며 단가 인상 영향",
        "직전월 미청구 비용 정산 처리 예정",
        "전월 과대 계상분 환입되지 않음",
        # ② 앞붙이 '미' 부정
        "전월 추정치 미환입으로 잔액 유지",
        "전월 미지급비용 미정산분 이월",
        "월말 추정 비용 미정산 상태",
        "전월 추정액 미역분개 상태",
        # ③ 확장 부정어(못|안|불가|보류|지연)
        "전월 추정치 역분개 못함",
        "전월 추정액 환입 못 했음",
        "미지급비용 역분개 안 함",
        "전월 추정치 환입 안됨",
        "미지급비용 정산 불가로 이월",
        "전월 추정치 환입 보류 중",
        "가결산 추정 정산 지연으로 차월 반영",
    ],
)
def test_negation_blocks_trueup_gate(text: str) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.NOT_APPLICABLE
    assert result.matched_tier is None
    assert result.exempt_missing_recovery_month is False
    assert result.trigger_phantom_reversal_audit is False
    assert len(result.negated_matches) >= 1


def test_negation_window_boundary_and_mixed_clauses() -> None:
    # 8자 초과 위치의 부정어는 앞선 역분개 매치를 무효화하지 않는다
    far_negation = "전월 추정치 역분개 반영으로 비용이 줄었고 추가 변동 없음"
    res_far = evaluate_reversal_gate(far_negation)
    assert res_far.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert res_far.matched_tier == 2
    assert res_far.negated_matches == ()

    # 한 문장에 부정된 매치와 유효한 매치가 함께 있으면 유효한 매치로 판정한다
    mixed_neg = "차월 환입 예정은 없으나 당월 미지급비용 역분개 반영 완료"
    res_mixed = evaluate_reversal_gate(mixed_neg)
    assert res_mixed.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert res_mixed.matched_tier == 2
    assert len(res_mixed.negated_matches) >= 1

    # has_negated_action 직접 호출 검증
    sample = "전월 추정치 환입 예정"
    match = ACCRUAL_ACTION_RE.search(sample)
    assert match is not None
    assert has_negated_action(sample, match) is True
    assert has_negated_action(sample, match, window=0) is False


def test_negation_causal_no_diff_and_an_false_positive_boundaries() -> None:
    # '역분개로 차이 없음'은 역분개가 실제 발생해 차이가 사라진 긍정 케이스다
    causal_ok = evaluate_reversal_gate("전월 추정치 역분개로 차이 없음")
    assert causal_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert causal_ok.matched_tier == 2
    assert causal_ok.negated_matches == ()

    # 반대로 '역분개로 처리 불가'는 역분개 자체가 불가하므로 부정 차단된다
    causal_blocked = evaluate_reversal_gate("전월 추정치 역분개로 처리 불가")
    assert causal_blocked.decision is ReversalGateDecision.NOT_APPLICABLE
    assert len(causal_blocked.negated_matches) >= 1

    # '안팎'·'안정화'처럼 부정 부사 '안'이 아닌 일반 어휘는 오차단하지 않는다
    approx_ok = evaluate_reversal_gate("전월 추정치 역분개(5억 안팎) 반영")
    assert approx_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    stable_ok = evaluate_reversal_gate("전월 추정치 환입으로 비용 안정화")
    assert stable_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP

    # 절 경계(쉼표·마침표·접속어) 너머의 부정어는 앞선 행위 어휘를 부정하지 않는다
    comma_ok = evaluate_reversal_gate("미지급비용 환입, 변동 없음")
    assert comma_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert comma_ok.matched_tier == 2
    assert comma_ok.negated_matches == ()

    period_ok = evaluate_reversal_gate("전월 추정치 역분개. 이슈 없음")
    assert period_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP

    conj_ok = evaluate_reversal_gate("미지급비용 정산 및 변동 없음")
    assert conj_ok.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP

    # 같은 절 안의 부정어는 절 경계가 뒤에 있어도 그대로 차단된다
    same_clause_neg = evaluate_reversal_gate("미지급비용 환입 없음, 차월 재검토")
    assert same_clause_neg.decision is ReversalGateDecision.NOT_APPLICABLE


@pytest.mark.parametrize(
    ("text", "expected_tier"),
    [
        ("전월 추정 역분개 3억과 하자보증충당부채 환입 5억이 함께 반영됨", 2),
        ("전월 미지급비용 정산 2억 및 당월 충당금 신규 설정 4억 동시 반영", 2),
        ("직전월 추정 비용 환입 2억과 대손충당금 조정 6억이 함께 발생", 2),
        ("전분기 말 추정 계상분 환입 2억과 대손충당금 조정 6억이 함께 발생", 3),
        ("월말 미청구 비용 인보이스 정산 1억 및 소송충당부채 8억 반영", 3),
    ],
)
def test_mixed_accounting_conflict_safety_valve(text: str, expected_tier: int) -> None:
    result = evaluate_reversal_gate(text)
    assert result.decision is ReversalGateDecision.CONFLICT_MIXED_ACCOUNTING_REVIEW
    assert result.matched_tier == expected_tier
    assert result.requires_mixed_accounting_review is True
    assert result.exempt_missing_recovery_month is False
    assert result.trigger_phantom_reversal_audit is False
    assert is_prior_month_accrual_trueup(text) is False


def test_result_is_immutable_and_deterministic() -> None:
    text = "전월 추정치 역분개 3억 반영"
    first = evaluate_reversal_gate(text)
    second = evaluate_reversal_gate(text)
    assert first == second

    with pytest.raises(FrozenInstanceError):
        first.decision = ReversalGateDecision.NOT_APPLICABLE  # type: ignore[misc]


def test_tier3_max_distance_boundary() -> None:
    """Tier 3 앵커·행위 어휘 간 30자 거리 제한이 실제로 동작하는지 변이 경계로 검증한다."""
    far_text = "전월 추정 비용이 " + "가" * 40 + " 환입"
    near_text = "전월 추정 비용이 " + "가" * 20 + " 환입"

    assert evaluate_reversal_gate(far_text).decision is ReversalGateDecision.NOT_APPLICABLE

    near_result = evaluate_reversal_gate(near_text)
    assert near_result.decision is ReversalGateDecision.PRIOR_MONTH_ACCRUAL_TRUEUP
    assert near_result.matched_tier == 3


def test_long_korean_input_no_catastrophic_backtracking() -> None:
    """공백 없는 긴 한글 입력에서도 정규식 백트래킹 지연이 발생하지 않아야 한다."""
    long_text = "전월" + "가" * 20_000
    started = time.perf_counter()
    result = evaluate_reversal_gate(long_text)
    elapsed = time.perf_counter() - started

    assert result.decision is ReversalGateDecision.NOT_APPLICABLE
    assert elapsed < 1.0, f"긴 한글 입력 처리 시간 초과: {elapsed:.3f}s"
