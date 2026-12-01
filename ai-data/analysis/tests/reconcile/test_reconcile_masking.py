"""P2 F5 금액 마스킹·거절·비율 분리(`reconcile/masking.py`) 오프라인 단위 테스트."""
from __future__ import annotations

import time

import pytest

from contracts import AmountDirection, AmountUnit
from reconcile.masking import (
    EXCLUDED_AMOUNT_TOKEN,
    NUMBER_TOKEN,
    PERCENT_REF_TOKEN,
    mask_explanation_amounts,
)


def test_masking_preserves_explicit_signs_outside_placeholder() -> None:
    text = "신규 수주 +12억, 단가 하락 -5억, 환입 △3억 및 반품 ▲2억 반영."
    res = mask_explanation_amounts(text)

    assert len(res.slots) == 4
    assert res.unit_rejections == ()
    assert res.percent_refs == ()
    assert "+DOC_01:AMT_01" in res.masked_text
    assert "-DOC_01:AMT_02" in res.masked_text
    assert "△DOC_01:AMT_03" in res.masked_text
    assert "▲DOC_01:AMT_04" in res.masked_text
    assert [s.explicit_sign for s in res.slots] == [1, -1, -1, -1]
    assert [s.krw_thousand_min for s in res.slots] == [1_200_000, 500_000, 300_000, 200_000]
    for raw in ("12억", "5억", "3억", "2억"):
        assert raw not in res.masked_text


def test_masking_groups_range_into_single_placeholder() -> None:
    text = "검수 지연으로 약 18~22억 매출 이연 예상."
    res = mask_explanation_amounts(text)

    assert len(res.slots) == 1
    slot = res.slots[0]
    assert slot.placeholder_id == "DOC_01:AMT_01"
    assert slot.is_range is True
    assert slot.is_approximate is True
    assert slot.krw_thousand_min == 1_800_000
    assert slot.krw_thousand_max == 2_200_000
    assert slot.amount_min_str == "18"
    assert slot.amount_max_str == "22억"
    assert slot.unit is AmountUnit.KRW_100M
    assert "DOC_01:AMT_01" in res.masked_text
    assert "18" not in res.masked_text
    assert "22" not in res.masked_text


def test_masking_excludes_ambiguous_and_rounded_amounts_without_digit_leak() -> None:
    text = "홍보비 3천 집행, 소액 수수료 1,234원 및 본계약 5억 발생."
    res = mask_explanation_amounts(text)

    assert len(res.slots) == 1
    assert res.slots[0].raw_text == "5억"
    assert res.slots[0].placeholder_id == "DOC_01:AMT_01"
    assert len(res.unit_rejections) == 2
    assert any(r.startswith("UNIT_AMBIGUOUS:") and "3천" in r for r in res.unit_rejections)
    assert any(r.startswith("NON_INTEGER_KRW_THOUSAND:") and "1,234원" in r for r in res.unit_rejections)
    assert res.masked_text.count(EXCLUDED_AMOUNT_TOKEN) == 2
    assert "3천" not in res.masked_text
    assert "1,234" not in res.masked_text
    assert "5억" not in res.masked_text


def test_masking_separates_percent_references_and_bases() -> None:
    text = "계획 대비 +10.5%p 상승, 전년 대비 (3.5%) 하락, 전월 대비 10~15% 감소, 금리 50bp 변동."
    res = mask_explanation_amounts(text)

    assert res.slots == ()
    assert res.unit_rejections == ()
    assert len(res.percent_refs) == 4
    assert res.masked_text.count(PERCENT_REF_TOKEN) == 4
    assert [p.percent_str for p in res.percent_refs] == ["10.5%p", "3.5%", "10~15%", "50bp"]
    assert [p.direction for p in res.percent_refs] == [
        AmountDirection.INCREASE,
        AmountDirection.DECREASE,
        AmountDirection.DECREASE,
        AmountDirection.NEUTRAL,
    ]
    assert [p.percent_base for p in res.percent_refs] == ["PLAN", "PY", "PM", None]


def test_masking_identifier_hyphen_not_negative_percent() -> None:
    text = "제품군A-10% 상승 반영."
    res = mask_explanation_amounts(text)

    assert len(res.percent_refs) == 1
    assert res.percent_refs[0].raw_text == "10%"
    assert res.percent_refs[0].direction is AmountDirection.INCREASE


def test_masking_zero_amount_text_returns_empty_slots() -> None:
    text = "특이 사항 없이 정상 집행되었습니다."
    res = mask_explanation_amounts(text)

    assert res.slots == ()
    assert res.unit_rejections == ()
    assert res.percent_refs == ()
    assert res.masked_text == text


def test_masking_unit_inference_and_doc_index() -> None:
    text = "총 1조, 부문 2억, 세부 300백만원, 경비 5000만원, 정산 2000원."
    res = mask_explanation_amounts(text, doc_index=12)

    assert [s.placeholder_id for s in res.slots] == [
        "DOC_12:AMT_01",
        "DOC_12:AMT_02",
        "DOC_12:AMT_03",
        "DOC_12:AMT_04",
        "DOC_12:AMT_05",
    ]
    assert [s.unit for s in res.slots] == [
        AmountUnit.KRW_TRILLION,
        AmountUnit.KRW_100M,
        AmountUnit.KRW_MILLION,
        AmountUnit.KRW_THOUSAND,
        AmountUnit.KRW_1,
    ]


def test_masking_rejects_invalid_doc_index() -> None:
    with pytest.raises(ValueError, match="doc_index"):
        mask_explanation_amounts("매출 5억 증가", doc_index=0)


def test_masking_parenthesized_percent_respects_sign_and_does_not_force_decrease() -> None:
    res_plus = mask_explanation_amounts("판촉비 증가(+5%) 반영.")
    assert len(res_plus.percent_refs) == 1
    assert res_plus.percent_refs[0].direction is AmountDirection.INCREASE

    res_plain = mask_explanation_amounts("매출 3억 증가(5%) 반영.")
    assert len(res_plain.slots) == 1
    assert len(res_plain.percent_refs) == 1
    assert res_plain.percent_refs[0].direction is not AmountDirection.DECREASE


def test_masking_bps_and_parser_v2_percent_and_spaced_won() -> None:
    res = mask_explanation_amounts("5억 원의 10% 반영, 금리 20~30bp 변동, 마진 1.5%포인트 및 3퍼센트 하락.")
    assert len(res.slots) == 1
    assert res.slots[0].raw_text == "5억 원"
    assert res.slots[0].krw_thousand_min == 500_000
    assert [p.percent_str for p in res.percent_refs] == ["10%", "20~30bp", "1.5%포인트", "3퍼센트"]
    assert res.masked_text.count(PERCENT_REF_TOKEN) == 4
    assert "DOC_01:AMT_01" in res.masked_text
    assert "5억 원" not in res.masked_text
    assert "20~30bp" not in res.masked_text


def test_masking_rejects_foreign_currency_and_allows_korean_compound_words() -> None:
    blocked = mask_explanation_amounts("3억 달러 결제, USD 50만 지급, $100K 추가, 2억 엔 발생.")
    assert blocked.slots == ()
    assert len(blocked.unit_rejections) == 4
    assert all(r.startswith("UNSUPPORTED_CURRENCY:") for r in blocked.unit_rejections)
    assert blocked.masked_text.count(EXCLUDED_AMOUNT_TOKEN) == 4
    for leaked in ("3억", "50만", "100K", "2억"):
        assert leaked not in blocked.masked_text

    allowed = mask_explanation_amounts("3억 불확실 요인, 5억엔진 개발비.")
    assert [s.krw_thousand_min for s in allowed.slots] == [300_000, 500_000]
    assert allowed.unit_rejections == ()


def test_masking_rejects_unparsed_numbers_and_allows_non_monetary_and_identifiers() -> None:
    blocked = mask_explanation_amounts("매출 5 억 감소, 조정 1,200,000 감소, 보조금 50000 지급.")
    assert blocked.slots == ()
    assert len(blocked.unit_rejections) == 3
    assert all(r.startswith("UNPARSED_NUMBER:") for r in blocked.unit_rejections)
    assert blocked.masked_text.count(EXCLUDED_AMOUNT_TOKEN) == 3
    for leaked in ("5 억", "1,200,000", "50000"):
        assert leaked not in blocked.masked_text

    allowed = mask_explanation_amounts("2026-10 10월에 11월로 이월, 5명이 5G 및 B2B 채널 3건 대응, 매출 4억 증가.")
    assert [s.krw_thousand_min for s in allowed.slots] == [400_000]
    assert allowed.unit_rejections == ()
    for kept in ("10월에", "11월로", "5명이", "5G", "B2B"):
        assert kept in allowed.masked_text


def test_masking_masks_short_general_numbers_without_rejection() -> None:
    text = "2026 회계연도 10/15 3/4분기 제3자 D+3 1인당 Top 10 1:1 ISO 9001 기준 매출 2억 증가."
    res = mask_explanation_amounts(text)

    assert [s.krw_thousand_min for s in res.slots] == [200_000]
    assert res.unit_rejections == ()
    assert NUMBER_TOKEN in res.masked_text
    for hidden in ("2026", "10/15", "제3자", "D+3", "Top 10", "1:1", "9001"):
        assert hidden not in res.masked_text


def test_masking_counter_quantities_pass_while_compound_words_reject() -> None:
    counters = (
        "고객 3만 명", "3만명", "주문 2천 건", "부품 5만 개", "차량 1만 대",
        "점포 1천 곳", "방문 3만 회", "회원 2만 명분", "계약 12345번", "티켓 123456장",
    )
    for phrase in counters:
        res = mask_explanation_amounts(f"{phrase}, 비용 5만 원 및 매출 3억 반영.")
        assert res.unit_rejections == (), f"오탐 거절 발생: {phrase} -> {res.unit_rejections}"
        assert [s.krw_thousand_min for s in res.slots] == [50, 300_000]
        assert NUMBER_TOKEN in res.masked_text

    must_reject = (
        "1,200,000 회수 예정", "매출 5 억 대비 감소", "5 억 부족",
        "1,200,000 개선 효과", "5 억 일부 이연", "1,200,000 시점 차이",
    )
    for phrase in must_reject:
        res = mask_explanation_amounts(phrase)
        assert len(res.unit_rejections) == 1, f"거절 누락: {phrase}"
        assert res.unit_rejections[0].startswith("UNPARSED_NUMBER:")
        assert EXCLUDED_AMOUNT_TOKEN in res.masked_text


def test_masking_blocks_spaced_single_char_leaks_and_masks_large_non_monetary_counts() -> None:
    for phrase in ("1,200,000 차이 발생", "1,200,000 대가 지급", "1,200,000 일이 지연"):
        res = mask_explanation_amounts(phrase)
        assert len(res.unit_rejections) == 1, f"누출 미차단: {phrase}"
        assert "1,200,000" not in res.masked_text

    large_counts = mask_explanation_amounts("주문 10,000건, 고객 1,200명, 계약 12345호, 매출 2억 증가.")
    assert large_counts.unit_rejections == ()
    assert [s.krw_thousand_min for s in large_counts.slots] == [200_000]
    for hidden in ("10,000", "1,200", "12345"):
        assert hidden not in large_counts.masked_text
    assert large_counts.masked_text.count(NUMBER_TOKEN) == 3


def test_masking_long_adversarial_input_avoids_regex_backtracking() -> None:
    spaced_50k = "1" + " " * 50_000 + "억"
    tilde_25k = "1~" * 25_000
    digits_50k = "1" * 50_000
    long_mix = ("10월에 5명이 B2B 5G USD " + "가" * 20) * 1200 + "최종 10억 증가."

    started = time.perf_counter()
    res_spaced = mask_explanation_amounts(spaced_50k)
    res_tilde = mask_explanation_amounts(tilde_25k)
    res_digits = mask_explanation_amounts(digits_50k)
    res_mix = mask_explanation_amounts(long_mix)
    elapsed = time.perf_counter() - started

    assert elapsed < 1.0
    assert res_spaced.unit_rejections == ()
    assert NUMBER_TOKEN in res_spaced.masked_text
    assert res_tilde.unit_rejections == ()
    assert len(res_digits.unit_rejections) == 1
    assert res_digits.masked_text == EXCLUDED_AMOUNT_TOKEN
    assert len(res_mix.slots) == 1
    assert res_mix.unit_rejections == ()
