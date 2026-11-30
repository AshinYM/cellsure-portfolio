"""F5 금액 파서 보강 시험: 공백 낀 '원'과 비율(%) 추출 (담당 A, CELL-207).

기존 `tests/test_amount_parser.py`(61건)는 수정하지 않고, 신규 요구사항만 검증한다.
LLM·네트워크·float은 쓰지 않는다.
"""
from __future__ import annotations

import random
from decimal import Decimal

import pytest
from pydantic import ValidationError

from reconcile.amount_parser import (
    ExtractedAmount,
    ExtractedPercent,
    extract_amounts,
    extract_percent_mentions,
)

EOK = 100_000


def _without_span(amount: ExtractedAmount) -> dict:
    return amount.model_dump(exclude={"raw_text", "start", "end"})


def _single_amount(text: str) -> ExtractedAmount:
    found = extract_amounts(text)
    assert len(found) == 1, found
    return found[0]


def _single_percent(text: str) -> ExtractedPercent:
    found = extract_percent_mentions(text)
    assert len(found) == 1, found
    return found[0]


# ---------- ① 공백 낀 '원' 지원 & 동등성 ----------


@pytest.mark.parametrize("compact", [
    "교통비 1,200,000원",
    "수수료 5천원",
    "정산 500천원",
    "전체 35억원",
    "라이선스 600백만원",
    "지급 3천5백만원",
    "수수료 5000만원",
    "증가 12억 3천만원",
    "수수료 1,234원",
    "수수료 500원",
    "약 5억원",
    "5억원 가량",
    "프로모션 +5억원",
    "외주비 -5억원",
    "비용 △5억원",
    "가을 캠페인 18~22억원",
    "집행 18억원~22억원",
    "혼합 1억 5천원",
    "혼합 1억 5천만원",
])
@pytest.mark.parametrize("sep", [" ", "  ", "\u00a0"])
def test_공백을_낀_원_표기는_붙여_쓴_원_표기와_값과_플래그가_같다(compact: str, sep: str) -> None:
    spaced = compact.replace("원", f"{sep}원")

    expected = extract_amounts(compact)
    actual = extract_amounts(spaced)

    assert len(actual) == len(expected) == 1
    assert spaced[actual[0].start:actual[0].end] == actual[0].raw_text
    assert actual[0].raw_text.endswith(f"{sep}원")
    assert _without_span(actual[0]) == _without_span(expected[0])


@pytest.mark.parametrize("text,expected_raw", [
    ("프로모션 5억\n원 증가", "5억"),
    ("프로모션 5억   원 증가", "5억"),
])
def test_줄바꿈이나_3칸_이상_공백을_넘긴_원은_붙이지_않는다(text: str, expected_raw: str) -> None:
    amount = _single_amount(text)

    assert amount.raw_text == expected_raw
    assert amount.krw_thousand_min == 5 * EOK


@pytest.mark.parametrize("text", [
    "단가 100\n원 상승",
    "단가 100   원 상승",
])
def test_숫자_뒤_줄바꿈이나_3칸_이상_공백을_넘긴_원은_금액으로_보지_않는다(text: str) -> None:
    assert extract_amounts(text) == ()


@pytest.mark.parametrize("text", [
    "마케팅비 5억 원이 증가",
    "마케팅비 5억 원은 이연",
    "마케팅비 5억 원을 집행",
    "마케팅비 5억 원의 10% 상승",
    "마케팅비 5억 원에 해당",
    "마케팅비 5억 원에서 절감",
    "마케팅비 5억 원으로 확대",
    "마케팅비 5억 원도 반영",
    "마케팅비 5억 원만 인식",
    "마케팅비 5억 원까지 허용",
    "마케팅비 5억 원부터 적용",
    "마케팅비 5억 원씩 분할",
    "마케팅비 5억 원가량 집행",
    "마케팅비 5억 원정도 예상",
    "마케팅비 5억 원내외 수준",
    "마케팅비 5억 원안팎 발생",
    "마케팅비 5억 원쯤 추정",
    "마케팅비 5억 원대 유지",
    "마케팅비 5억 원짜리 계약",
    "마케팅비 5억 원에는 반영",
    "마케팅비 5억 원으로는 부족",
    "마케팅비 5억 원에도 미달",
    "마케팅비 5억 원이라도 집행",
])
def test_공백_낀_원_뒤에_조사나_접미사가_오면_금액으로_읽는다(text: str) -> None:
    amount = _single_amount(text)
    baseline = _single_amount(text.replace("5억 원", "5억원"))

    assert amount.raw_text == "5억 원"
    assert amount.krw_thousand_min == amount.krw_thousand_max == 5 * EOK
    assert text[amount.start:amount.end] == "5억 원"
    assert _without_span(amount) == _without_span(baseline)


@pytest.mark.parametrize("expr,expected_val", [
    ("5000만원", 50_000),
    ("3천5백만원", 35_000),
    ("1,200,000원", 1_200),
    ("600백만원", 600_000),
    ("5천원", 5),
    ("1억5천만원", 150_000),
    ("32억원", 3_200_000),
])
@pytest.mark.parametrize("suffix", [
    "인데", "이지만", "이면", "에는", "으로는", "에도", "이었으나", "이라도", "하고",
])
def test_공백_없이_붙여_쓴_원은_뒤_어미와_무관하게_기존과_동일하게_추출한다(
    expr: str, expected_val: int, suffix: str,
) -> None:
    text = f"당월 {expr}{suffix} 실적 변동"
    amount = _single_amount(text)

    assert amount.raw_text == expr and "원" in amount.raw_text
    assert amount.krw_thousand_min == amount.krw_thousand_max == expected_val
    assert (amount.unit_ambiguous, amount.is_rounded, amount.is_range) == (False, False, False)
    assert (amount.explicit_sign, amount.is_approximate) == (None, False)


@pytest.mark.parametrize("text,expected_pairs", [
    ("투자액이 5000만원인데 실제는 적다", [("5000만원", 50_000)]),
    ("3천만원이었으나", [("3천만원", 30_000)]),
    ("1,200,000원이지만", [("1,200,000원", 1_200)]),
    ("600백만원인데", [("600백만원", 600_000)]),
    ("5천원이면", [("5천원", 5)]),
    ("3만원에는", [("3만원", 30)]),
    ("1억5천만원인데", [("1억5천만원", 150_000)]),
    ("합계가 3억원인데 1억원 초과", [("3억원", 300_000), ("1억원", 100_000)]),
])
def test_붙여_쓴_원_골든_회귀_케이스를_정확히_추출한다(
    text: str, expected_pairs: list[tuple[str, int]],
) -> None:
    found = extract_amounts(text)

    assert [(a.raw_text, a.krw_thousand_min) for a in found] == expected_pairs
    assert all(not a.unit_ambiguous and not a.is_rounded for a in found)


@pytest.mark.parametrize("text,expected_raw,expected_val,ambiguous", [
    ("5억 원가 상승", "5억", 5 * EOK, False),
    ("2억 원천징수 반영", "2억", 2 * EOK, False),
    ("3천 원인 분석", "3천", None, True),
    ("5000만 원재료 단가 상승", "5000만", None, True),
    ("1억 5천 원가 상승", "1억 5천", 150_000, False),
    ("1억 원재료비 증가", "1억", 1 * EOK, False),
    ("5억 원본 확인", "5억", 5 * EOK, False),
    ("3억 원래 예산", "3억", 3 * EOK, False),
    ("2억 원칙 적용", "2억", 2 * EOK, False),
    ("4억 원장 대조", "4억", 4 * EOK, False),
    ("5억 원인데 확인 필요", "5억", 5 * EOK, False),
])
def test_원가_원인_원천징수_같은_명사는_통화_단위_원으로_오탐하지_않는다(
    text: str, expected_raw: str, expected_val: int | None, ambiguous: bool,
) -> None:
    amount = _single_amount(text)

    assert amount.raw_text == expected_raw
    assert amount.krw_thousand_min == expected_val
    assert amount.unit_ambiguous is ambiguous


@pytest.mark.parametrize("text", [
    "단가 100 원가 상승",
    "이슈 3 원인 분석",
    "항목 10 원재료 확보",
    "건수 2 원천징수 신고",
])
def test_숫자_뒤_공백과_원_시작_명사는_금액으로_추출하지_않는다(text: str) -> None:
    assert extract_amounts(text) == ()


# ---------- ② 비율(%) 추출 보조 함수 ----------


@pytest.mark.parametrize("text,raw,expected,is_point", [
    ("전년비 단가 10% 상승 영향", "10%", Decimal("10"), False),
    ("매출 비중 12.5％ 증가", "12.5％", Decimal("12.5"), False),
    ("단가 10 % 인상", "10 %", Decimal("10"), False),
    ("할인율 8퍼센트 확대", "8퍼센트", Decimal("8"), False),
    ("할인율 8.5 퍼센트가 확대", "8.5 퍼센트", Decimal("8.5"), False),
    ("영업이익률 2.5%p 개선", "2.5%p", Decimal("2.5"), True),
    ("영업이익률 2.5%P 개선", "2.5%P", Decimal("2.5"), True),
    ("원가율 1.2％p 하락", "1.2％p", Decimal("1.2"), True),
    ("원가율 3 %p 하락", "3 %p", Decimal("3"), True),
    ("이익률 1.5퍼센트포인트 상승", "1.5퍼센트포인트", Decimal("1.5"), True),
    ("이익률 1.5 퍼센트포인트가 상승", "1.5 퍼센트포인트", Decimal("1.5"), True),
    ("이익률 2퍼센트 포인트 하락", "2퍼센트 포인트", Decimal("2"), True),
    ("이익률 3%포인트 상승", "3%포인트", Decimal("3"), True),
    ("이익률 3％포인트 상승", "3％포인트", Decimal("3"), True),
    ("이익률 3%pt 상승", "3%pt", Decimal("3"), True),
    ("이익률 3%PT 상승", "3%PT", Decimal("3"), True),
    ("이익률 3% 단독 상승", "3%", Decimal("3"), False),
    ("첨부 3%ptx 참조", "3%", Decimal("3"), False),
    ("첨부 10%pdf 참조", "10%", Decimal("10"), False),
    ("금리 50bp 인상", "50bp", Decimal("0.50"), True),
    ("스프레드 25bps 확대", "25bps", Decimal("0.25"), True),
    ("금리 100 bp 상승", "100 bp", Decimal("1.00"), True),
    ("금리 12.5BP 하락", "12.5BP", Decimal("0.125"), True),
    ("금리 30BPS 축소", "30BPS", Decimal("0.30"), True),
])
def test_비율_단위와_퍼센트포인트를_정확한_Decimal로_추출한다(
    text: str, raw: str, expected: Decimal, is_point: bool,
) -> None:
    item = _single_percent(text)

    assert item.raw_text == raw
    assert text[item.start:item.end] == raw
    assert item.percent_min == item.percent_max == expected
    assert item.is_range is False
    assert item.is_point is is_point


@pytest.mark.parametrize("text,sign", [
    ("단가 +10% 상승", 1),
    ("단가 -10% 하락", -1),
    ("단가 −10% 하락", -1),
    ("이익률 △2.5%p 감소", -1),
    ("이익률 ▲2.5%p 감소", -1),
    ("금리 +25bp 인상", 1),
    ("금리 -50bp 인하", -1),
    ("금리 △30bps 축소", -1),
    ("금리 ▲15 bp 하락", -1),
    ("금리 -20~30bp 변동", -1),
    ("(-1.5%p)", -1),
    ("단가 10% 상승", None),
    ("A-10% 코드", None),
])
def test_비율_앞_부호는_span_바깥에서_explicit_sign으로_표시한다(text: str, sign: int | None) -> None:
    item = _single_percent(text)

    assert item.explicit_sign == sign
    assert item.raw_text[0].isdigit()
    assert text[item.start:item.end] == item.raw_text


@pytest.mark.parametrize("text,approx", [
    ("약 10% 상승", True),
    ("대략 2.5%p 하락", True),
    ("10% 가량 증가", True),
    ("10% 내외 변동", True),
    ("10% 안팎 유지", True),
    ("10% 정도 상승", True),
    ("10% 쯤 감소", True),
    ("10% 상승", False),
    ("2.5%p 개선", False),
])
def test_비율_근사_표지를_구분한다(text: str, approx: bool) -> None:
    assert _single_percent(text).is_approximate is approx


@pytest.mark.parametrize("text,raw,low,high,is_point", [
    ("단가 약 10~15% 상승", "10~15%", Decimal("10"), Decimal("15"), False),
    ("할인율 10%~15% 적용", "10%~15%", Decimal("10"), Decimal("15"), False),
    ("이익률 1.5~2.5%p 개선", "1.5~2.5%p", Decimal("1.5"), Decimal("2.5"), True),
    ("이익률 1.5%p~2.5%p 개선", "1.5%p~2.5%p", Decimal("1.5"), Decimal("2.5"), True),
    ("물량 10~15퍼센트 증가", "10~15퍼센트", Decimal("10"), Decimal("15"), False),
    ("물량 10퍼센트~15퍼센트 증가", "10퍼센트~15퍼센트", Decimal("10"), Decimal("15"), False),
    ("역순 15~10% 표기", "15~10%", Decimal("10"), Decimal("15"), False),
    ("금리 20~30bp 인상", "20~30bp", Decimal("0.20"), Decimal("0.30"), True),
    ("금리 20bp~30bp 인상", "20bp~30bp", Decimal("0.20"), Decimal("0.30"), True),
    ("스프레드 20bps~30bps 변동", "20bps~30bps", Decimal("0.20"), Decimal("0.30"), True),
])
def test_비율_범위는_한_span으로_최소_최대와_근사를_표시한다(
    text: str, raw: str, low: Decimal, high: Decimal, is_point: bool,
) -> None:
    item = _single_percent(text)

    assert item.raw_text == raw
    assert text[item.start:item.end] == raw
    assert (item.percent_min, item.percent_max) == (low, high)
    assert item.is_range is True
    assert item.is_approximate is True
    assert item.is_point is is_point


def test_퍼센트와_퍼센트포인트가_섞인_표기는_한_범위로_합치지_않는다() -> None:
    found = extract_percent_mentions("매출 10%~2%p 변동")

    assert [(p.raw_text, p.is_point, p.is_range) for p in found] == [
        ("10%", False, False),
        ("2%p", True, False),
    ]


def test_퍼센트포인트와_bp가_섞인_표기는_한_범위로_합치지_않는다() -> None:
    found = extract_percent_mentions("이익률 1.5%p~50bp 및 10%~50bp 변동")

    assert [(p.raw_text, p.percent_min, p.is_point, p.is_range) for p in found] == [
        ("1.5%p", Decimal("1.5"), True, False),
        ("50bp", Decimal("0.50"), True, False),
        ("10%", Decimal("10"), False, False),
        ("50bp", Decimal("0.50"), True, False),
    ]


def test_비율_뒤에_금액이_물결로_이어지면_범위로_합치지_않는다() -> None:
    text = "변동 10%~20억 수준"

    assert [(p.raw_text, p.is_range) for p in extract_percent_mentions(text)] == [("10%", False)]
    assert [(a.raw_text, a.krw_thousand_min) for a in extract_amounts(text)] == [("20억", 20 * EOK)]


def test_금액과_비율이_함께_나오면_각자_자기_span만_독립적으로_추출한다() -> None:
    text = "프로모션 5억 원의 10% 추가 집행, 이익률 -1.5%p 영향"

    amounts = extract_amounts(text)
    percents = extract_percent_mentions(text)

    assert [(a.raw_text, a.krw_thousand_min) for a in amounts] == [("5억 원", 5 * EOK)]
    assert [(p.raw_text, p.percent_min, p.is_point, p.explicit_sign) for p in percents] == [
        ("10%", Decimal("10"), False, None),
        ("1.5%p", Decimal("1.5"), True, -1),
    ]


@pytest.mark.parametrize("text", [
    "",
    "신규 프로모션 32억 증가",
    "OPEX_10% 계정",
    "v2.5% 버전",
    "10월 실적과 3명 충원",
    "회선 속도 100Mbps 지원",
    "심박 80bpm 측정",
    "코드 50bpa 적용",
])
def test_비율이_아닌_문장에서는_추출하지_않는다(text: str) -> None:
    assert extract_percent_mentions(text) == ()


def test_비율_결과_모델은_불변이고_float과_모순된_입력을_거부한다() -> None:
    item = _single_percent("단가 10% 상승")

    with pytest.raises(ValidationError):
        item.raw_text = "20%"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10%", start=0, end=3, percent_min=10.0, percent_max=Decimal("10"),  # type: ignore[arg-type]
            is_range=False, is_point=False, explicit_sign=None, is_approximate=False,
        )
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10~15%", start=0, end=6, percent_min=Decimal("15"), percent_max=Decimal("10"),
            is_range=True, is_point=False, explicit_sign=None, is_approximate=True,
        )
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10%", start=0, end=3, percent_min=Decimal("10"), percent_max=Decimal("12"),
            is_range=False, is_point=False, explicit_sign=None, is_approximate=False,
        )
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10%", start=0, end=4, percent_min=Decimal("10"), percent_max=Decimal("10"),
            is_range=False, is_point=False, explicit_sign=None, is_approximate=False,
        )
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10%", start=0, end=3, percent_min=Decimal("NaN"), percent_max=Decimal("10"),
            is_range=False, is_point=False, explicit_sign=None, is_approximate=False,
        )
    with pytest.raises(ValidationError):
        ExtractedPercent(
            raw_text="10%", start=0, end=3, percent_min=True, percent_max=Decimal("10"),  # type: ignore[arg-type]
            is_range=False, is_point=False, explicit_sign=None, is_approximate=False,
        )


def test_비율_파서는_무작위_입력에서도_예외_없이_위치와_Decimal_불변식을_지킨다() -> None:
    rng = random.Random(207)
    tokens = [
        "1", "2.5", "10", "15", "%", "％", "%p", "퍼센트", "퍼센트포인트", "포인트",
        " ", "~", "+", "-", "△", "약", "가량", "억", "원", "A", "OPEX_01", "(", ")", "\n",
    ]
    for _ in range(2000):
        text = "".join(rng.choice(tokens) for _ in range(rng.randint(0, 14)))
        found = extract_percent_mentions(text)
        assert all(text[p.start:p.end] == p.raw_text for p in found), text
        assert all(prev.end <= nxt.start for prev, nxt in zip(found, found[1:])), text
        assert all(isinstance(p.percent_min, Decimal) and isinstance(p.percent_max, Decimal) for p in found), text
