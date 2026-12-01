"""소명 금액 파서 시험 (담당 A, P2 F5 · FR-M6-14 · CELL-207).

파서는 소명 본문에서 금액 표현을 정규식으로 찾아 천원 정수로 바꾼다. LLM·네트워크·float은 쓰지 않는다.
시험 문장은 `docs/research/03_p2_reconciliation_rag_audit.md` §1.2 7대 예외와 §4.1 Golden TC-01~12에서 가져왔다.
"""
import random

import pytest

from reconcile.amount_parser import ExtractedAmount, extract_amounts

EOK = 100_000    # 1억 = 100,000천원


def values(text):
    return [(a.krw_thousand_min, a.krw_thousand_max) for a in extract_amounts(text)]


def single(text):
    found = extract_amounts(text)
    assert len(found) == 1, found
    return found[0]


# ---------- 단위 환산 ----------
def test_억_표기를_천원_정수로_바꾼다():
    found = extract_amounts("신규 프로모션 32억, 매체 단가 상승 18억")

    assert [a.raw_text for a in found] == ["32억", "18억"]
    assert values("신규 프로모션 32억, 매체 단가 상승 18억") == [(32 * EOK,) * 2, (18 * EOK,) * 2]


def test_소수_억_표기를_정확히_바꾼다():
    assert values("광고비 0.6억 감소, 매체비 1.8억") == [(60_000, 60_000), (180_000, 180_000)]


def test_억_뒤_5천은_5천만원으로_읽는다():
    amount = single("GPU 서버 1억 5천 추가")

    assert amount.raw_text == "1억 5천"
    assert amount.krw_thousand_min == amount.krw_thousand_max == 150_000


def test_백만원_단위_혼용을_바꾼다():
    assert single("라이선스 600백만원").krw_thousand_min == 600_000


def test_천_백_묶음과_만원을_함께_읽는다():
    assert single("지급 3천5백만원").krw_thousand_min == 35_000


def test_숫자_뒤_만원_단위를_바꾼다():
    assert single("수수료 5000만원").krw_thousand_min == 50_000


@pytest.mark.parametrize("text,expected", [
    ("교통비 1,200,000원", 1_200),
    ("수수료 5천원", 5),
    ("정산 500천원", 500),
    ("전체 35억원", 35 * EOK),
])
def test_원_단위_표기를_천원으로_바꾼다(text, expected):
    assert single(text).krw_thousand_min == expected


def test_조_단위와_억_단위를_함께_읽는다():
    assert single("연간 1조 5천억 규모").krw_thousand_min == 1_500_000_000


def test_골든_TC_05_단위_혼용_세_항목():
    text = "GPU 서버 1억 5천, 라이선스 600백만원, 클라우드 10억"

    assert values(text) == [(150_000,) * 2, (600_000,) * 2, (1_000_000,) * 2]


# ---------- 금액이 아닌 숫자 ----------
@pytest.mark.parametrize("text", [
    "10월 실적과 2026년 계획, 3명 충원, 2회 지연",
    "OPEX_05 계정 DOC_01 문서",
    "전년비 단가 10% 상승 영향",
    "고객 3만 명 증가",
    "신규 서비스 런칭에 따른 마케팅 확대",
    "내부 이슈로 전년 대비 비용 단순 증가",
    "",
])
def test_금액이_아닌_숫자는_찾지_않는다(text):
    assert extract_amounts(text) == ()


def test_단위가_모호한_표기는_금액_값을_비우고_표시한다():
    amount = single("검수 지연 3천 발생")

    assert amount.unit_ambiguous is True
    assert amount.krw_thousand_min is None and amount.krw_thousand_max is None


def test_원이_없는_만_단위도_모호하게_표시한다():
    assert single("인건비 5000만 증가").unit_ambiguous is True


# ---------- 부호·근사·범위 ----------
@pytest.mark.parametrize("text,sign", [
    ("프로모션 +15억", 1), ("프로모션 -15억", -1), ("프로모션 −15억", -1),
    ("프로모션 △15억", -1), ("프로모션 ▲15억", -1), ("프로모션 15억", None), ("(-15억)", -1),
])
def test_앞에_붙은_부호를_따로_표시한다(text, sign):
    amount = single(text)

    assert amount.explicit_sign == sign
    assert amount.raw_text == "15억"


def test_연결_기호는_부호로_보지_않는다():
    assert single("A-15억").explicit_sign is None


def test_골든_TC_04_상쇄_문장은_부호와_함께_두_항목():
    found = extract_amounts("프로모션 +35억 집행, 외주 이연으로 -15억 절감(10월 집행)")

    assert [(a.explicit_sign, a.krw_thousand_min) for a in found] == [(1, 35 * EOK), (-1, 15 * EOK)]


def test_골든_TC_06_범위는_최소_최대와_근사로_표시한다():
    amount = single("가을 캠페인 약 18~22억 수준 집행")

    assert amount.raw_text == "18~22억"
    assert (amount.krw_thousand_min, amount.krw_thousand_max) == (18 * EOK, 22 * EOK)
    assert amount.is_range is True and amount.is_approximate is True


def test_양쪽에_단위가_있는_범위도_읽는다():
    amount = single("집행 18억~22억")

    assert (amount.krw_thousand_min, amount.krw_thousand_max) == (18 * EOK, 22 * EOK)
    assert amount.is_approximate is True      # 근사 표지가 없어도 범위는 근사로 본다


@pytest.mark.parametrize("text,approx", [
    ("약 2.4억", True), ("대략 2.4억", True), ("2.4억 가량", True), ("2.4억 안팎", True),
    ("2.4억 내외", True), ("2.4억 정도", True), ("2.4억", False), ("신규 계약 2.4억 체결", False),
])
def test_근사_표지가_있을_때만_근사로_표시한다(text, approx):
    assert single(text).is_approximate is approx


@pytest.mark.parametrize("text,resolution", [
    ("2.4억", 10_000), ("32억", 100_000), ("600백만원", 1_000), ("1억 5천", 10_000), ("5천원", 1),
])
def test_표기_정밀도를_천원_정수로_알려준다(text, resolution):
    assert single(text).resolution_krw_thousand == resolution


@pytest.mark.parametrize("text,thousand,rounded", [
    ("수수료 1,234원", 1, True), ("수수료 500원", 1, True), ("수수료 5천원", 5, False),
])
def test_천원_미만은_반올림하고_표시한다(text, thousand, rounded):
    amount = single(text)

    assert (amount.krw_thousand_min, amount.is_rounded) == (thousand, rounded)


# ---------- 위치·순서·구분 ----------
def test_골든_TC_03_부모와_자식_세_항목의_위치가_원문과_맞는다():
    text = "총 30억 초과(프로모션 20억, 외주 10억)"

    found = extract_amounts(text)

    assert values(text) == [(30 * EOK,) * 2, (20 * EOK,) * 2, (10 * EOK,) * 2]
    assert all(text[a.start:a.end] == a.raw_text for a in found)
    assert all(prev.end <= nxt.start for prev, nxt in zip(found, found[1:]))


def test_구분자_없이_이어진_같은_단위는_두_금액으로_나눈다():
    assert values("32억 18억") == [(32 * EOK,) * 2, (18 * EOK,) * 2]


def test_공백_없이_쉼표로_이어진_금액도_따로_찾는다():
    assert values("프로모션 20억,10억 외주") == [(20 * EOK,) * 2, (10 * EOK,) * 2]


@pytest.mark.parametrize("text,expected", [
    ("증가 12억 3천만원", 1_230_000),
    ("증가 1억5천만원", 150_000),
    ("증가 3억 5천만원, 2억", 350_000),
])
def test_억_뒤에_천만원이_이어지는_표기를_합친다(text, expected):
    assert extract_amounts(text)[0].krw_thousand_min == expected


def test_억_뒤에_숫자만_오면_합치지_않는다():
    found = extract_amounts("프로모션 20억 3명 충원")

    assert [a.raw_text for a in found] == ["20억"]


def test_골든_TC_10_다중_셀_문장은_두_항목():
    found = extract_amounts("고객사 검수 10월 지연으로 매출 -30억, 외주비 -10억 이월")

    assert [(a.explicit_sign, a.krw_thousand_min) for a in found] == [(-1, 30 * EOK), (-1, 10 * EOK)]


@pytest.mark.parametrize("text,expected", [
    ("신규 프로모션 20억, 외주비 이연 10억", [20 * EOK, 10 * EOK]),
    ("채용 지연으로 인건비 35억 절감", [35 * EOK]),
])
def test_골든_TC_02_TC_07_금액_추출(text, expected):
    assert [a.krw_thousand_min for a in extract_amounts(text)] == expected


# ---------- 불변·타입 ----------
def test_무작위_입력에서도_예외_없이_위치_불변식을_지킨다():
    rng = random.Random(7)
    tokens = ["1", "2", "30", "5천", "3백", "억", "만", "원", "조", "천", " ", ",", ".", "~", "+", "-", "△", "약",
              "명", "월", "32억", "1억 5천", "600백만원", "가량", "(", ")", "A", "OPEX_01", "%"]

    for _ in range(3000):
        text = "".join(rng.choice(tokens) for _ in range(rng.randint(0, 12)))
        found = extract_amounts(text)
        assert all(text[a.start:a.end] == a.raw_text for a in found), text
        assert all(prev.end <= nxt.start for prev, nxt in zip(found, found[1:])), text



def test_결과는_정수이고_음수가_없다():
    for amount in extract_amounts("1억 5천, 600백만원, 약 18~22억, 5천원"):
        assert isinstance(amount.krw_thousand_min, int) and not isinstance(amount.krw_thousand_min, bool)
        assert amount.krw_thousand_min >= 0 and amount.krw_thousand_max >= amount.krw_thousand_min


def test_결과_모델은_바꿀_수_없다():
    amount = single("32억")

    with pytest.raises(Exception):
        amount.raw_text = "다른 값"
    assert isinstance(amount, ExtractedAmount)
