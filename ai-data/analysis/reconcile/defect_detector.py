"""P2 F5 소명 논리 결함 탐지 순수 Python 규칙 모듈 (담당 B, CELL-207).

추가 LLM 호출 없이 결정론적 어휘·구문 규칙으로 다음 2종의 논리 결함을 탐지한다.
결함 코드 키는 `reconcile/amount_reconciler.py`의 `_DEFECT_QUESTION_MAP`과 정확히 일치한다.

- `"동어반복_단순재진술"`: 구체적 운영 원인(물량·단가·프로젝트·채용·캠페인·계약·설비·이연·역분개 등)
  없이 수치·방향·계정명만 반복하는 단순 재진술
- `"원인불명_추상표현"`: 구체적 이벤트·대상 없이 추상적·회피성 표현에 의존하는 소명
  (같은 문장에 구체적 운영 원인이 함께 명시되어 있으면 오탐을 방지한다.)

패키지 경계 규칙(`AGENTS.md` 4장 3번):
- 표준 라이브러리만 사용하며 `audit/`·`llm_client`·`vector_store`를 import하지 않는다.
- `MISSING_RECOVERY_MONTH`는 `reconcile/pipeline.py`(담당 A)가 담당하므로 여기서 생성하지 않는다.
- 입력 길이 상한(`MAX_DEFECT_SCAN_CHARS`)과 중첩 수량자 배제로 선형 시간(ReDoS 방지)을 보장한다.
"""
from __future__ import annotations

import re

DEFECT_TAUTOLOGY = "동어반복_단순재진술"
DEFECT_VAGUE_CAUSE = "원인불명_추상표현"

MAX_DEFECT_SCAN_CHARS = 4_000

_SP = r"[ \t\u00a0]{0,2}"
_ACCOUNT_TAIL_GUARD = r"(?![ \t\u00a0]?(?:비|료|사용료|비용|용역비|운반비|훈련비|상각비))"

# 구체적 운영 원인 신호(원인불명 추상표현 오탐 방지 가드):
# - 단순 재무 결과어(매출/비용/판관비/실적/증가/감소 등)나 추상어(이슈/상황/여건 등)는 제외한다.
# - 묶음 끝 계정 꼬리 가드로 '~비/~료/~사용료/~비용' 계정명은 운영 원인으로 보지 않는다.
# - 단어 안쪽 부분매치(예: 특'이사'항, '이전'보다)를 막기 위해 흔한 2글자어는 구체 조합·경계만 허용한다.
_CONCRETE_CAUSE_RE = re.compile(
    r"(?:"
    # 1. 물량·거래·고객·가입·채널
    r"물량|물동량|출고|입고|출하|발주|수주|주문|판매량|거래량|처리" + _SP + r"건수|트래픽|가동률|생산량|재고"
    r"|고객사|거래처|대리점|총판|제휴사|제휴|협력사|공급사|벤더|파트너|대행사|가맹점|매장|지점|거점|센터"
    r"|(?:제휴|판매|신규|유통|온라인|오프라인)" + _SP + r"채널"
    r"|가입자|구독자|이용자|회원|유입|이탈|해지|전환율|객단가|재구매"
    # 2. 단가·가격·계약·조건·물류·자재
    r"|단가|가격|요금제|요금|마진|할인|리베이트|장려금|지원금|보조금|사은품|쿠폰|포인트|프로모션|판촉물"
    r"|계약|재계약|갱신|체결|납품|납기|선적|통관|관세|운임|물류|배송|택배|창고|보관|협상"
    r"|원자재|원재료|부품|자재|소재|유가|전력|로열티|라이선스"
    # 3. 인력·채용·노무·급여
    r"|채용|입사|퇴사|퇴직|이직|증원|충원|감원|인력|인원|공석|배치|파견|외주|도급|용역|컨설팅|출장"
    r"|교대|야간|연장" + _SP + r"근로|휴일" + _SP + r"근무|초과" + _SP + r"근무|특근"
    r"|수당|성과급|상여금|인센티브|임금|연봉|마케터|개발자|엔지니어"
    # 4. 마케팅·광고매체·캠페인·행사·제품
    r"|캠페인|런칭|론칭|출시|신제품|신규" + _SP + r"서비스|기획전|이벤트|행사|전시회|박람회|세미나|컨퍼런스|팝업"
    r"|배너|검색" + _SP + r"광고|영상" + _SP + r"광고|SNS|포털|매체|미디어|브랜딩|인쇄|제작|시안|진열|선물세트"
    # 5. 프로젝트·IT·설비·시설·이전
    r"|프로젝트|과제|구축|개발|고도화|마이그레이션|클라우드|서버|인프라|솔루션|소프트웨어|하드웨어|보안|유지보수|장애|복구|점검"
    r"|시스템" + _SP + r"(?:구축|개발|교체|고도화|장애|복구|점검|도입|이관|업그레이드)"
    r"|설비|장비|기계|공장|(?:생산|제조|조립)" + _SP + r"라인|증설|교체|수선|보수|공사|인테리어|리모델링|R&D|연구개발"
    r"|(?:사무(?:실|공간)|거점|공장|센터|서버)" + _SP + r"이전"
    r"|(?<![가-힣])이사" + _SP + r"(?:비|비용|일정|진행|완료)"
    # 6. 회계·결산·시점·정산·세무·법무·캘린더
    r"|이연|이월|순연|선집행|선지급|후불|선급|분할|안분|감가상각|상각|대손"
    r"|역" + _SP + r"분개|역" + _SP + r"기표|환입|가결산|추정치|추정액|추정분|미지급|미청구|충당금|손상|평가손실|처분|매각|폐기"
    r"|(?:대금|추정|차액|인보이스|제휴사)" + _SP + r"정산"
    r"|검수|청구|세금계산서|인보이스|환급|추징|과징금|합의금|배상금|위약금|소송|세무"
    r"|영업일수|공휴일|연휴|명절|추석|설날|설" + _SP + r"연휴|비수기|성수기|신학기|휴가철|계절성|환율|금리"
    r")" + _ACCOUNT_TAIL_GUARD,
    re.IGNORECASE,
)

# 결함 2: 원인불명 추상·회피성 표현
_VAGUE_CAUSE_RE = re.compile(
    r"(?:"
    # 기타/내부/외부/경영/운영 + 추상 명사
    r"기타" + _SP + r"(?:(?:내부|외부|대외|운영|경영|일반|제반)" + _SP + r")?(?:이슈|사유|요인|사항|원인|변수|사정|항목|건)"
    r"|(?:내부|외부|대외|경영|운영|회사|본부|팀|부서)" + _SP + r"(?:이슈|사정|사유|사안|여건|요인|상황|변수)"
    r"|(?:단순|일반)" + _SP + r"(?:이슈|사유|요인|원인|사항)"
    # 시장/영업/경기/업황 + 추상 상태어 (뒤따르는 상태 서술어까지 하나의 추상구로 묶음)
    r"|(?:전반적(?:인)?" + _SP + r")?(?:시장|영업|경영|사업|대외|외부|산업|업계)" + _SP
    + r"(?:상황|환경|여건|분위기|흐름|동향|추세|변수)(?:" + _SP + r"(?:변화|악화|부진|침체|둔화|변동|호조|개선|영향))?"
    r"|(?:업황|경기)" + _SP + r"(?:악화|부진|침체|둔화|변화|변동|호조|개선|영향)"
    # 복합/다수/제반/여러/다양한/전반적 + 추상 명사
    r"|(?:제반|전반적(?:인)?|복합적(?:인)?|다수(?:의)?|여러(?:" + _SP + r"가지)?|다양한|복수(?:의)?|각종)" + _SP
    + r"(?:(?:복합적(?:인)?|내부|외부|기타)" + _SP + r")?(?:여건|요인|사유|이슈|원인|변수|상황|사항|환경)"
    + r"(?:" + _SP + r"(?:변화|악화|부진|변동|영향))?"
    # 원인 미파악·회피성 기재
    r"|(?:원인|사유|이유)" + _SP + r"(?:불명|미상|미파악|미확인|파악" + _SP + r"중|확인" + _SP + r"중)"
    r"|(?:특이" + _SP + r"사항|별도" + _SP + r"(?:사유|이유))" + _SP + r"없"
    r"|(?:추후|별도)" + _SP + r"확인" + _SP + r"(?:필요|예정)"
    r")"
)

# 방향·증감·차이 결과 표현 (동어반복 판정용)
_DIRECTION_RE = re.compile(
    r"(?:"
    r"증가|감소|상승|하락|확대|축소|초과|하회|상회|미달|부진|둔화|악화|개선|호조|급증|급감|증감"
    r"|늘(?:어났|어남|어나|었|어|음)"
    r"|줄(?:어들었|어듦|어들|었|어|음)"
    r"|높아(?:졌|짐|지)|낮아(?:졌|짐|지)"
    r"|(?:차이|갭|편차|변동)" + _SP + r"(?:발생|확대|축소|증가|감소|존재|있)"
    r")"
)

_AMOUNT_OR_NUMBER_RE = re.compile(
    r"[+-]?\d{1,3}(?:,\d{3})*(?:\.\d{1,4})?" + _SP + r"(?:조|억|천만|백만|만|천|원|%|퍼센트|bp|배|건|개월|월|분기|년)?"
    r"|[+-]?\d+(?:\.\d{1,4})?" + _SP + r"(?:조|억|천만|백만|만|천|원|%|퍼센트|bp|배|건|개월|월|분기|년)?"
)

_WORD_TOKEN_RE = re.compile(r"[가-힣A-Za-z]+")

# 어절 끝의 조사·서술 어미(단어 앞/중간 글자를 자르지 않도록 어절 끝에만 적용)
_TRAILING_SUFFIX_RE = re.compile(
    r"(?:"
    r"하였습니다|했습니다|되었습니다|됐습니다|하였음|했음|되었음|됐음|합니다|됩니다|입니다|습니다|ㅂ니다"
    r"|하였다|했다|되었다|됐다|하여|해서|하며|하고|되어|돼서|되며|되고|함|됨|임"
    r"|(?<=[가-힣]{2})(?:해|돼)"
    r"|으로는|으로|에서는|에서|에게는|에게|에는|에도|까지|부터|처럼|같이|보다|조차|마저"
    r"|은|는|이|가|을|를|의|에|로|와|과|도|만"
    r")$"
)

# 단순 재진술 판정에서 허용되는 비원인 재무·계정·기준·방향·부사·기능 어간 집합
_REPETITIVE_FINANCE_STEMS = frozenset({
    # 계정·재무 지표 (3글자 이상 '~비/~료' 계정명은 _count_residual_content_tokens에서 일반 규칙으로 처리)
    "영업이익", "당기순이익", "영업비용", "영업수익", "제품매출", "상품매출", "서비스매출",
    "매출액", "매출원가", "매출", "수익", "이익", "손익", "손실", "실적", "실적치",
    "급여", "퇴직급여", "세금과공과",
    "경비", "비용", "원가", "지출", "집행액", "집행분", "집행", "금액", "수치", "규모", "수준",
    # 비교 기준·시점
    "연초계획", "연초", "당초", "예상", "계획", "예산", "목표",
    "전년동기", "전년동월", "전년", "작년", "지난해", "금년", "올해", "전월", "기존",
    "계획대비", "예산대비", "목표대비", "전년대비", "전월대비", "전년동기대비", "전년동월대비",
    "전기", "당월", "금월", "이번", "이전", "전분기", "당분기", "대비", "기준", "비교", "비해",
    # 방향·변동·결과
    "증가", "감소", "상승", "하락", "확대", "축소", "초과", "하회", "상회", "미달",
    "부진", "둔화", "악화", "개선", "호조", "급증", "급감", "증감", "변동", "변화",
    "차이", "갭", "편차", "영향", "결과",
    "늘어", "늘었", "늘음", "늘어남", "늘어났", "늘어나",
    "줄어", "줄었", "줄음", "줄어듦", "줄어들었", "줄어들",
    "높아졌", "높아짐", "낮아졌", "낮아짐",
    "발생", "반영", "기록", "나타남", "나타났", "보임", "보였", "유지", "지속", "이어짐", "이어졌",
    # 단순 수식·부사·기능어
    "단순", "일부", "소폭", "대폭", "다소", "약간", "크게", "많이", "적게", "매우",
    "상당히", "현저히", "전체", "전반", "전반적", "일시적", "지속적", "점진적",
    "주요", "주로", "인해", "인한", "따른", "따라", "때문", "위해", "통해", "대한", "관련",
    "있", "없", "및", "등",
})


def _strip_account_name(text: str, account_name: str | None) -> str:
    if not account_name:
        return text
    cleaned = account_name.strip()
    if not cleaned:
        return text
    result = re.sub(re.escape(cleaned), " ", text)
    compact = re.sub(r"\s+", "", cleaned)
    if compact and compact != cleaned:
        result = re.sub(re.escape(compact), " ", result)
    return result


def _has_concrete_cause(text: str) -> bool:
    return bool(_CONCRETE_CAUSE_RE.search(text))


def _is_vague_cause(text: str, *, has_concrete: bool) -> bool:
    if has_concrete:
        return False
    return bool(_VAGUE_CAUSE_RE.search(text))


def _count_residual_content_tokens(text: str) -> int:
    """계정명·금액·비교기준·방향어·기능어를 제외한 실질 원인 어휘 개수를 반환한다."""
    without_numbers = _AMOUNT_OR_NUMBER_RE.sub(" ", text)
    residual = 0
    for token in _WORD_TOKEN_RE.findall(without_numbers):
        if token in _REPETITIVE_FINANCE_STEMS:
            continue
        stem = _TRAILING_SUFFIX_RE.sub("", token)
        if not stem or stem in _REPETITIVE_FINANCE_STEMS:
            continue
        if len(stem) >= 3 and stem[-1] in "비료" and not stem.endswith("재료"):
            continue
        if len(stem) >= 2:
            residual += 1
    return residual


def _is_tautology(text: str) -> bool:
    # 추상 표현 구문 자체에 포함된 상태어(예: "영업 환경 악화")는 동어반복 방향 카운트에서 제외한다.
    text_outside_vague = _VAGUE_CAUSE_RE.sub(" ", text)
    direction_matches = _DIRECTION_RE.findall(text_outside_vague)
    if not direction_matches:
        return False
    # 패턴 A: 추상 표현 밖에서 방향·변동 표현이 2회 이상 반복되고 실질 원인 어휘가 없을 때만 동어반복
    if len(direction_matches) >= 2:
        return _count_residual_content_tokens(text_outside_vague) == 0
    # 패턴 B: 계정명·비교기준·금액·방향·기능어를 제거했을 때 남는 실질 원인 어휘가 없는 단순 재진술
    return _count_residual_content_tokens(text) == 0


def detect_logic_defects(
    raw_text: str,
    *,
    account_name: str | None = None,
) -> tuple[str, ...]:
    """소명 원문에서 논리 결함 코드(`동어반복_단순재진술`, `원인불명_추상표현`)를 탐지한다.

    반환값은 `reconcile_explanation(..., extra_defects=...)`에 바로 전달할 수 있는
    불변 `tuple[str, ...]`이며, 중복 없이 고정 순서로 반환한다.
    """
    if not isinstance(raw_text, str):
        raise TypeError(f"raw_text는 문자열이어야 합니다: {raw_text!r}")
    if account_name is not None and not isinstance(account_name, str):
        raise TypeError(f"account_name은 문자열 또는 None이어야 합니다: {account_name!r}")

    scanned = raw_text[:MAX_DEFECT_SCAN_CHARS].strip()
    if not scanned:
        return ()

    text_for_scan = _strip_account_name(scanned, account_name)
    has_concrete = _has_concrete_cause(text_for_scan)

    defects: list[str] = []
    if _is_tautology(text_for_scan):
        defects.append(DEFECT_TAUTOLOGY)
    if _is_vague_cause(text_for_scan, has_concrete=has_concrete):
        defects.append(DEFECT_VAGUE_CAUSE)
    return tuple(defects)
