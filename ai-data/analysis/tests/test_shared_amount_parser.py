"""최상위 공용 모듈 `amount_parser.py` 승격·호환 경로·패키지 경계 검증 (담당 A, CELL-207).

공용 범위: 금액·비율 표현 → 숫자 변환(`extract_amounts`, `extract_percent_mentions`)만 공용화한다.
마스킹·유출 검사 정규식(`annual_plan/advisor.py`, `qna/verifier.py`, `qna/orchestrator.py`,
`report_r_builder.py`)은 목적(재현율 우선)이 달라 각자 유지한다.
"""
from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path

import amount_parser
import reconcile.amount_parser as legacy_parser

ANALYSIS_DIR = Path(__file__).resolve().parents[1]
EXPECTED_EXPORTS = (
    "ExtractedAmount",
    "ExtractedPercent",
    "extract_amounts",
    "extract_percent_mentions",
)


def test_최상위_공용_모듈에서_금액과_비율_변환을_직접_임포트해_사용할_수_있다() -> None:
    amounts = amount_parser.extract_amounts("신규 계약 5억 원과 18~22억 원 증액 반영")
    assert [a.raw_text for a in amounts] == ["5억 원", "18~22억 원"]
    assert amounts[0].krw_thousand_min == 500_000
    assert (amounts[1].krw_thousand_min, amounts[1].krw_thousand_max) == (1_800_000, 2_200_000)

    percents = amount_parser.extract_percent_mentions("매출 12.3% 증가, 마진 50bp 개선")
    assert [p.raw_text for p in percents] == ["12.3%", "50bp"]
    assert percents[0].percent_min == Decimal("12.3") and percents[0].is_point is False
    assert percents[1].percent_min == Decimal("0.50") and percents[1].is_point is True


def test_기존_reconcile_amount_parser_경로는_공용_모듈과_동일한_심볼을_재노출한다() -> None:
    assert tuple(amount_parser.__all__) == EXPECTED_EXPORTS
    assert tuple(legacy_parser.__all__) == EXPECTED_EXPORTS
    for name in EXPECTED_EXPORTS:
        assert getattr(legacy_parser, name) is getattr(amount_parser, name), name


def test_공용_amount_parser는_다른_분석_모듈을_임포트하지_않고_기존_경로는_얇은_shim이다() -> None:
    shared_src = (ANALYSIS_DIR / "amount_parser.py").read_text(encoding="utf-8")
    shared_tree = ast.parse(shared_src)
    allowed_roots = {"__future__", "dataclasses", "decimal", "pydantic", "re", "typing"}

    for node in ast.walk(shared_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] in allowed_roots, alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] in allowed_roots, node.module

    shim_src = (ANALYSIS_DIR / "reconcile" / "amount_parser.py").read_text(encoding="utf-8")
    shim_tree = ast.parse(shim_src)
    for node in ast.walk(shim_tree):
        assert not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Import))
        if isinstance(node, ast.ImportFrom) and node.module:
            assert node.module in {"__future__", "amount_parser"}, node.module
