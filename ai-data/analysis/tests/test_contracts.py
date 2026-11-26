"""contracts.py 시험: 금액은 천원 정수만, 갭은 파이썬 규칙(갭 정의서 GD-13)과 일치해야 한다."""
from decimal import Decimal

import pytest
from pydantic import ValidationError

from contracts import ExplanationDoc, MonthlyPnl, ValueType, gap_rate_of


def pnl_kwargs(**over):
    base = dict(
        fiscal_year=2026, month=10, year_month="2026-10", value_type="ACTUAL",
        org_id="ORG_MKT", org_name="마케팅본부", sheet_type="OPEX",
        account_code="OPEX_01", account_name="판매촉진비",
        base_amount=1_000_000, curr_amount=1_500_000, gap_amount=500_000,
        gap_rate=Decimal("0.5"),
    )
    base.update(over)
    return base


def test_정상_행은_통과하고_금액은_정수로_유지된다():
    row = MonthlyPnl(**pnl_kwargs())
    assert row.value_type is ValueType.ACTUAL
    assert isinstance(row.curr_amount, int) and row.gap_amount == 500_000


@pytest.mark.parametrize("field", ["base_amount", "curr_amount", "gap_amount"])
def test_소수_금액은_거부한다(field):
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(**{field: 1.5}))


def test_문자열_금액은_거부한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(curr_amount="1500000"))


def test_갭_금액은_현재값_빼기_기준값이어야_한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(gap_amount=400_000))


def test_year_month는_연도_월과_일치해야_한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(year_month="2026-09"))


def test_year_month_형식이_틀리면_거부한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(year_month="2026-1"))


def test_추정_구분은_ESTIMATE로_받는다():
    row = MonthlyPnl(**pnl_kwargs(value_type="ESTIMATE"))
    assert row.value_type is ValueType.ESTIMATE


def test_알_수_없는_버전_구분은_거부한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(value_type="FORECAST"))


def test_기준값이_0이면_증감률은_None이어야_한다():
    row = MonthlyPnl(**pnl_kwargs(base_amount=0, curr_amount=300, gap_amount=300, gap_rate=None))
    assert row.gap_rate is None
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(base_amount=0, curr_amount=300, gap_amount=300, gap_rate=Decimal("1")))


def test_증감률이_계산값과_다르면_거부한다():
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(gap_rate=Decimal("0.4")))


def test_gap_rate_of는_기준값_절댓값으로_나누고_소수_넷째_자리로_반올림한다():
    assert gap_rate_of(1_000, 500) == Decimal("0.5000")
    assert gap_rate_of(-1_000, 500) == Decimal("0.5000")  # 분모는 |기준값|
    assert gap_rate_of(3, 1) == Decimal("0.3333")
    assert gap_rate_of(0, 10) is None


def test_JSON_숫자_증감률은_정확히_Decimal로_읽힌다():
    row = MonthlyPnl.model_validate_json(
        '{"fiscal_year":2026,"month":10,"year_month":"2026-10","value_type":"ACTUAL",'
        '"org_id":"O","org_name":"O","sheet_type":"OPEX","account_code":"A","account_name":"A",'
        '"base_amount":3,"curr_amount":4,"gap_amount":1,"gap_rate":0.3333}'
    )
    assert row.gap_rate == Decimal("0.3333")


def test_소명_문서는_메타데이터_7개_필드를_갖는다():
    doc = ExplanationDoc.model_validate({
        "doc_id": "EXP_202610_ORG_MKT_OPEX_01",
        "text": "추석 프로모션 대금 정산.",
        "metadata": {
            "org_id": "ORG_MKT", "org_name": "마케팅본부", "account_code": "OPEX_01",
            "sheet_type": "OPEX", "year_month": "2026-10", "gap_amount": 500_000,
            "tags": ["#프로모션"],
        },
    })
    # 필수 7개 필드 + 선택 필드 approval_status(CELL-207, 기본 APPROVED). 벡터 메타데이터 인코딩은 7개 필드만 쓴다.
    assert set(doc.metadata.model_dump()) == {
        "org_id", "org_name", "account_code", "sheet_type", "year_month", "gap_amount", "tags", "approval_status",
    }
    assert doc.metadata.approval_status.value == "APPROVED"


def test_소명_태그는_샵으로_시작해야_한다():
    with pytest.raises(ValidationError):
        ExplanationDoc.model_validate({
            "doc_id": "X", "text": "t",
            "metadata": {"org_id": "O", "org_name": "O", "account_code": "A", "sheet_type": "OPEX",
                         "year_month": "2026-10", "gap_amount": 1, "tags": ["프로모션"]},
        })


# ---------- P2/P3 예약 선택 필드(담당 B와 합의 11/25) ----------
def test_상위_조직과_단위사업_필드는_없어도_되고_기본값은_None이다():
    row = MonthlyPnl(**pnl_kwargs())
    assert row.parent_org_id is None and row.business_unit_code is None


def test_상위_조직과_단위사업_필드를_줄_수_있다():
    row = MonthlyPnl(**pnl_kwargs(parent_org_id="BU_SALES", business_unit_code="UNIT_01"))
    assert (row.parent_org_id, row.business_unit_code) == ("BU_SALES", "UNIT_01")


@pytest.mark.parametrize("field", ["parent_org_id", "business_unit_code"])
def test_상위_조직과_단위사업_필드는_빈_문자열을_거부한다(field):
    with pytest.raises(ValidationError):
        MonthlyPnl(**pnl_kwargs(**{field: ""}))
