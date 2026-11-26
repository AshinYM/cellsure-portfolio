## 핵심 결정 요약 & 목차(TOC)
> 참고 설계(비확정). 충돌 시 `AGENTS.md`·`contracts.py`(확정 계약) 우선 — 이 문서를 근거로 확정 계약·코드를 바꾸지 않는다. 통째로 읽지 말고 아래 라인 범위만 부분 열람한다(라인은 이 파일 기준). 코드 예시의 float·억원은 천원 `int` + 비율 `Decimal`로 바꿔 이식한다.

- **원칙**: X-13·Prophet 같은 시계열 모델은 배제. 결정론 휴리스틱 + `holidays`(+ `korean-lunar-calendar`) + 일평균 분해만 사용.
- **계정 캘린더 프로필 4종**: `CALENDAR_DAY_SUB`(달력 일수) · `BIZ_DAY_SENSITIVE`(영업일수) · `HOLIDAY_EVENT_SENSITIVE`(연휴·이벤트) · `FIXED_ACCRUAL`(보정 안 함).
- **비교 기준 5단계 우선순위**: ① 설(1~2월)·추석(9~10월) 월 이동(`curr_lunar_month != py_lunar_month`) → 2개월 합산 YoY ② 선거·스포츠·단말 출시·일회성 기저 → YoY+QoQ+3M MA ③ 민감 계정 |Δ영업일수| 또는 |Δ달력일수| ≥2일 → 일평균 보정 ④ 계절성 강함(CV_MoM > 1.3×CV_YoY, 지수 ≥1.12/≤0.88) → MoM 배제, YoY 우선 ⑤ 기본 = Plan + YoY + 3M MA.
- **캘린더 사례(테스트용)**: 설 2025-01-29 → 2026-02-17 → 2027-02-07(02-09 대체), 추석 2025-10-06 → 2026-09-25 → 2027-09-15, 지방선거 2026-06-03.
- **일평균 2요인 분해(잔차 0)**: `V1−V0 = r0×(D1−D0) + (r1−r0)×D1` = 일수 효과 + 순수 일평균 효과. 12개월 상관은 추세 제거 Spearman, `|ρ| ≥0.55` AND `p <0.06`일 때만 유효(scipy 직접 의존성 선언 없음 — 도입 시 확인).
- **합성 소명**: OpenDART MD&A 어휘 사용. 캘린더 착시 20~30%, M:N 복합 인과, 공통(3개 사업부) vs 국소 함정(1개 사업부 3개 팀) 대조, 모호 소명 ~10%. 30건 배합 = 공통 2·국소 함정 1·M:N 5·모호 3.
- **통합 체크리스트**: `kr_calendar`·`baseline_recommender`·`daily_run_rate`·`synthetic_data_gen` 4모듈(각 0.5일). ※ P1 `recommended_baseline`의 1순위(영업일 차이 ≥2 또는 명절 이동)와 ①·③이 대응.

| 섹션 | 라인 | 핵심 내용 (소절 시작 라인) |
| --- | --- | --- |
| §1 비교 기준 | 27–137 | 5단계 룰 · `recommend_comparison_baselines` 예시 — 프로필 4종 L31 · Decision Tree L42 |
| §2 한국 캘린더 | 139–302 | 명절 이동·대체공휴일 · 테스트 케이스 — 라이브러리 L141 · 2025~27 사례 L149 · `kr_calendar.py` L158 |
| §3 일평균 보정 | 304–448 | 2요인 분해 공식 · 신뢰도 게이트 — 분해·Spearman L306 · LLM 컨텍스트 JSON L381 |
| §4 합성 소명 | 450–498 | 현실감 있는 합성 시나리오 제작 — MD&A 어휘 L454 · 5가지 팁 L462 · 1-Shot 프롬프트 L477 |
| §5 통합 | 500–507 | 모듈별 연동 지점 · 공수 |

# 한국 대기업(통신·미디어·IT 구독) FP&A 비교 기준 자동 제안 및 한국형 캘린더·시즌 보정 설계서

> [!IMPORTANT]
> 본 가이드는 **1주 내 구현 가능한 Easy & Useful 수준**을 목표로, 과도한 시계열 모델(X-13ARIMA, Prophet 등)을 배제하고 **결정론적 Python 휴리스틱 + 경량 캘린더 라이브러리 + 일평균 분해(Daily Run-rate)**만으로 경영기획실 실무 품질의 비교 기준 제안과 시즌 보정을 구현하는 방법을 정리했습니다.

---

## 1. FP&A 비교 기준 자동 제안 의사결정 규칙 (Heuristic / Decision Tree)

통신·미디어·IT 구독 서비스는 **계정마다 달력/휴일에 반응하는 메커니즘이 완전히 다릅니다.** 따라서 비교 기준을 제안하기 전에 먼저 모든 손익 계정에 **4가지 캘린더 민감도 프로필(`calendar_profile`)**을 매핑해 두어야 합니다.

### 1.1 통신·미디어·IT 계정별 캘린더 민감도 프로필 (4분류)

| 프로필 코드 (`calendar_profile`) | 대표 계정 (통신·미디어·IT) | 핵심 일수 분모 | 캘린더/시즌 영향 특징 |
| :--- | :--- | :---: | :--- |
| **`CALENDAR_DAY_SUB`** | 무선(MNO/MVNO)·초고속인터넷·IPTV·OTT 월정액 구독 매출 | **달력 총일수** (`28/29/30/31일`) | 평일/공휴일 구분 없이 365일 과금. 단, 2월(28일) vs 1·3월(31일)의 **일수 차(-9.7%)**가 MoM 왜곡 유발 |
| **`BIZ_DAY_SENSITIVE`** | B2B/AIDC/클라우드 구축 검수, 단말기 개통·유통, 고객센터/외주 용역비 | **실질 영업일수** (평일 - 공휴일) | 명절·선거일·대체공휴일로 영업일수가 2일 이상 줄면 개통·검수·공수 집행이 급감(또는 익월 이월) |
| **`HOLIDAY_EVENT_SENSITIVE`** | 해외 로밍 매출, VOD/OTT 광고·결제, 커머스/선물하기, 프로모션 마케팅비 | **연휴일수 / 이벤트 플래그** | 추석·설 연휴 장기화(로밍↑, 선물하기↑), 월드컵·올림픽(트래픽·중계권료·광고↑), 선거(문자/광고↑)에 급변 |
| **`FIXED_ACCRUAL`** | 감가상각비(5G/IDC), 무형자산상각, 임차료, 정액 인건비, IFRS 15 마케팅비 상각 | **보정 안 함 (`NONE`)** | 일수 보정 시 오히려 왜곡 발생. 연초 계획(`vs Plan`), 직전 추세(`3M MA`), 기저효과 중심으로 비교 |

---

### 1.2 비교 기준 자동 제안 Decision Tree (우선순위 룰)

실무에서는 `"직전 추정 대비(vs LE)"`만 보면 연초 목표 이탈이나 계절성 착시를 놓치므로, Python 룰 엔진이 아래 **5단계 우선순위 트리**를 평가해 **Primary 비교 기준 1개 + Secondary 보완 기준 1~2개**를 자동 제안합니다.

```mermaid
flowchart TD
    S["갭 항목 입력<br/>(계정 프로필 + 캘린더 메타 + 12M 이력)"] --> R1{"Rule 1: 설(1~2월) 또는<br/>추석(9~10월) 전년 대비 월 이동?"}
    R1 -->|"Yes"| A1["제안: 2개월 합산 YoY (1~2월 / 9~10월)<br/>+ 단월 YoY 착시 경고"]
    R1 -->|"No"| R2{"Rule 2: 대형 이벤트/일회성<br/>(선거/월드컵/단말출시/기저효과)?"}
    R2 -->|"Yes"| A2["제안: YoY(이벤트 주석) +<br/>직전 3개월 이동평균(3M MA) / QoQ 병행"]
    R2 -->|"No"| R3{"Rule 3: 민감 계정 &<br/>|Δ영업일수| >= 2일 또는 |Δ달력일수| >= 2일?"}
    R3 -->|"Yes"| A3["제안: 일평균 보정(Daily Run-rate) 병행<br/>+ 총액 vs 일수효과 분해 제시"]
    R3 -->|"No"| R4{"Rule 4: 계절성 지수 강함<br/>(CV_MoM > 1.3 * CV_YoY 또는<br/>HOLIDAY_EVENT 계정)?"}
    R4 -->|"Yes"| A4["제안: MoM 대신 YoY(전년 동월 대비) 우선<br/>+ 연초 계획(vs Plan) 병행"]
    R4 -->|"No"| A5["기본 제안: 연초 계획(vs Plan) +<br/>전년 동월(YoY) + 최근 추세(3M MA)"]
```

#### 의사결정 규칙 요약 테이블 (차년도 경영계획 검증 포함)

| 상황 / 트리거 조건 (Python 정량 기준) | 자동 제안 비교 기준 | 경영기획실 해설 가이드 (LLM 주입용) |
| :--- | :--- | :--- |
| **설(1~2월) / 추석(9~10월) 월 이동 발생** (`curr_lunar_month != py_lunar_month`) | **`1~2월` 또는 `9~10월` 합산 YoY** (단월 YoY 보류) | "전년과 명절 소재 월이 달라 단월 YoY 비교 시 착시 발생 → 2개월 누계 YoY로 실질 성장률 판단" |
| **영업일수 차이 `\|ΔBizDays\| >= 2일`** (`BIZ_DAY_SENSITIVE` 계정) | **영업일 일평균(Working-Day Run-rate) YoY/MoM** | "영업일수 변동에 따른 기계적 증감을 제외한 일평균 순수 증감 확인 필요" |
| **달력일수 차이 `\|ΔCalDays\| >= 2일`** (예: 2월 vs 1·3월, `CALENDAR_DAY_SUB` 계정) | **달력 일평균(Calendar-Day Run-rate) MoM** 또는 **YoY** | "2월(28일)은 1월(31일) 대비 일수가 9.7% 적어 단순 MoM 비교 부적절 → 일평균 MoM 또는 YoY 비교" |
| **계절성 계수 이탈 (`Seasonal_Index >= 1.12` or `<= 0.88`)** 또는 `HOLIDAY_EVENT_SENSITIVE` | **MoM 배제 → `YoY` 우선 + `vs Plan`** | "계절 패턴이 뚜렷한 계정이므로 전월비(MoM) 대신 전년 동월비(YoY) 기준 해석 권고" |
| **선거·글로벌 스포츠·대형 단말 출시·전년 일회성 기저효과 존재** | **`QoQ` + `3M 이동평균` + `정상화 YoY`** | "특수 이벤트/일회성 기저효과 혼입 → 분기 흐름(QoQ) 및 최근 3개월 런레이트로 기저 체력 검증" |
| **차년도 경영계획(Next-Year Plan) 검증 모드** (`plan_gap_vs_le_pct >= 5%` or 차년도 월별 영업일/명절 이동) | **`전년 실적 대비(YoY)` + `캘린더 보정 기준` + `연간 Run-rate`** | "직전 추정(LE) 단순 외삽 금지 → 차년도 공휴일·연휴 이동분 선반영 후 월별 배분 적정성 검증" |

```python
from typing import Dict, Any, List

def recommend_comparison_baselines(
    account_profile: str,       # "CALENDAR_DAY_SUB" | "BIZ_DAY_SENSITIVE" | "HOLIDAY_EVENT_SENSITIVE" | "FIXED_ACCRUAL"
    cal_diff: Dict[str, Any],   # kr_calendar 모듈 출력값
    has_one_off_base: bool = False,
    mom_cv: float = 0.0,        # 최근 12개월 MoM 변동계수
    yoy_cv: float = 0.0,        # 최근 12개월 YoY 변동계수
    mode: str = "MONTHLY_GAP",  # "MONTHLY_GAP" | "NEXT_YEAR_PLAN_AUDIT"
) -> Dict[str, Any]:
    primary = "VS_PLAN_AND_YOY"
    secondary: List[str] = ["3M_MOVING_AVG"]
    reasons: List[str] = []
    avoid: List[str] = ["VS_PREV_ESTIMATE_ONLY"]

    # Rule 1: 설/추석 월 이동 (최우선)
    if cal_diff["lunar_shift_pair"]:  # 예: "1~2월(설)" 또는 "9~10월(추석)"
        primary = f"COMBINED_MONTH_YOY ({cal_diff['lunar_shift_pair']})"
        secondary = ["VS_PLAN", "DAILY_RUN_RATE_YOY"]
        avoid.append("SINGLE_MONTH_YOY")
        reasons.append(
            f"{cal_diff['lunar_shift_name']} 소재 월이 전년({cal_diff['py_lunar_month']}월)에서 "
            f"당년({cal_diff['curr_lunar_month']}월)으로 이동하여 단월 YoY 왜곡 발생"
        )

    # Rule 2: 선거/글로벌 이벤트/일회성 기저효과
    if cal_diff["major_events_curr"] or cal_diff["major_events_py"] or has_one_off_base:
        secondary.insert(0, "QOQ_AND_3M_RUN_RATE")
        ev = cal_diff["major_events_curr"] + [f"전년:{e}" for e in cal_diff["major_events_py"]]
        reasons.append(f"특수 이벤트/기저효과 존재({', '.join(ev) or '일회성'}) → QoQ·3M 추세 병행 필요")

    # Rule 3: 영업일수/달력일수 급변 (고정비 제외)
    if account_profile == "BIZ_DAY_SENSITIVE" and abs(cal_diff["yoy_biz_days_diff"]) >= 2:
        secondary.insert(0, "WORKING_DAY_RUN_RATE")
        reasons.append(f"전년 동월 대비 영업일수 {cal_diff['yoy_biz_days_diff']:+d}일 변동 → 영업일 일평균 보정 필수")
    elif account_profile == "CALENDAR_DAY_SUB" and abs(cal_diff["mom_cal_days_diff"]) >= 2:
        secondary.insert(0, "CALENDAR_DAY_RUN_RATE_MOM")
        avoid.append("RAW_MOM")
        reasons.append(f"전월 대비 달력일수 {cal_diff['mom_cal_days_diff']:+d}일 차이(월 길이 효과) → 일평균 보정 권고")

    # Rule 4: 계절성 강한 계정 → MoM 대신 YoY 우선
    if account_profile == "HOLIDAY_EVENT_SENSITIVE" or (yoy_cv > 0 and mom_cv > yoy_cv * 1.3):
        if primary == "VS_PLAN_AND_YOY":
            primary = "YOY_PRIORITY_OVER_MOM"
        avoid.append("RAW_MOM")
        reasons.append("계절·연휴 변동성이 큰 계정이므로 MoM 대신 YoY 기준 해석 권장")

    # Rule 5: 고정비/상각비 계정은 일수 보정 제외
    if account_profile == "FIXED_ACCRUAL":
        primary = "VS_PLAN_AND_3M_RUN_RATE"
        secondary = ["YOY"]
        avoid.append("DAILY_RUN_RATE_ADJUSTMENT")
        reasons = ["고정비·상각성 계정으로 일수 보정 불필요(연초 계획 및 직전 런레이트 대비 검증)"]

    # 차년도 계획 검증 모드 보강
    if mode == "NEXT_YEAR_PLAN_AUDIT":
        secondary.append("NEXT_YEAR_CALENDAR_REPHASING")

    return {
        "primary_baseline": primary,
        "secondary_baselines": list(dict.fromkeys(secondary))[:2],
        "avoid_baselines": list(dict.fromkeys(avoid)),
        "rule_reasons": reasons,
    }
```

---

## 2. 한국형 캘린더·시즌 이벤트 자동 계산 경량 구현 패턴 (Python)

### 2.1 파이썬 오픈소스 선택 기준 (`vacanza/holidays` + `korean-lunar-calendar`)

| 라이브러리 | 장점 | 한계 | 추천 용도 |
| :--- | :--- | :--- | :---: |
| **`holidays` (`vacanza/holidays`)** | `holidays.KR` 내장. 법정공휴일·대체공휴일·선거일 자동 계산, **dict 인터페이스(`.put()`, `del`)로 임시공휴일·사내 창립기념일 즉시 오버라이드 가능** | 정부 깜짝 임시공휴일(예: 국군의 날 등)은 패키지 릴리즈 전 수동 오버라이드 필요 | ✅ **메인 엔진 (필수)** |
| **`korean-lunar-calendar`** | 음력 `1/1`(설)·`8/15`(추석) 정확한 양력 변환, 윤달 처리, 오프라인 100% 동작 | 공휴일·대체공휴일 규칙 미포함 | ✅ **명절 월 이동/주말 겹침 계산 보조** |
| `holidayskr` | 한국 전용 경량 패키지 | 내부 정적 JSON 구조라 동적 오버라이드/커스텀 휴일 추가 불편 | ❌ 비추천 (`holidays`로 대체) |

### 2.2 실제 2025 ↔ 2026 ↔ 2027 한국 캘린더 핵심 변동 사례 (테스트 케이스용)

| 구분 | 2025년 | 2026년 | 2027년 | FP&A 핵심 주의 포인트 |
| :--- | :--- | :--- | :--- | :--- |
| **설날** | **1월 29일(수)** (1월 소재) | **2월 17일(화)** (2월 이동, 5일 연휴) | **2월 7일(일)** (2월, 2/9 대체공휴일) | **2025→2026: 1~2월 합산 필수!** (1월 영업일 급증, 2월 급감) |
| **추석** | **10월 6일(월)** (10월 소재, 최장 7일 연휴) | **9월 25일(금)** (9월 이동, 4일 연휴) | **9월 15일(수)** (9월 소재, 3일 연휴) | **2025→2026: 9~10월 합산 필수!** (로밍/커머스 10월→9월 이동) |
| **선거일** | (정기 전국선거 없음 / 보궐·임시 확인) | **6월 3일(수) 제9회 전국동시지방선거** | (정기 전국선거 없음) | 2026년 6월 영업일 -1일, 통신 문자·광고 트래픽 일시 증가 |
| **글로벌 행사** | (대형 글로벌 스포츠 적음) | **2월 동계올림픽 / 6~7월 북중미 월드컵 / 9~10월 아시안게임** | (아시안컵 등) | 2026년 미디어 중계권료·OTT 트래픽·광고·로밍 특수 |

### 2.3 바로 실행 가능한 경량 모듈 (`kr_calendar.py`)

```bash
pip install --upgrade holidays korean-lunar-calendar
```

```python
import calendar
from datetime import date, timedelta
from typing import Dict, Any, List, Optional, Tuple
import holidays
from korean_lunar_calendar import KoreanLunarCalendar

# 1) 외부 이벤트 + 정부 임시공휴일 경량 오버라이드 테이블 (JSON/YAML로 외부화 권장)
CUSTOM_TEMP_HOLIDAYS: Dict[date, str] = {
    date(2025, 1, 27): "임시공휴일(설 연휴)",
    # 향후 정부 임시공휴일 발표 시 1줄 추가
}

MACRO_EVENTS: Dict[Tuple[int, int], List[str]] = {
    (2026, 2): ["밀라노-코르티나 동계올림픽"],
    (2026, 6): ["제9회 전국동시지방선거(6/3)", "2026 FIFA 북중미 월드컵 개막"],
    (2026, 7): ["2026 FIFA 북중미 월드컵 본선/결승"],
    (2026, 9): ["아이치-나고야 아시안게임", "플래그십 스마트폰(iPhone) 신규 출시 시즌"],
    (2026, 10): ["아이치-나고야 아시안게임 폐막"],
}

def get_kr_holidays(years: List[int]) -> holidays.HolidayBase:
    kr = holidays.country_holidays("KR", years=years, language="ko")
    for dt, name in CUSTOM_TEMP_HOLIDAYS.items():
        if dt.year in years:
            kr[dt] = name
    return kr

def get_lunar_holiday_info(year: int, lunar_month: int, lunar_day: int) -> Dict[str, Any]:
    """음력 설(1,1) 또는 추석(8,15)의 양력 날짜, 3일 연휴 주말 겹침 및 대체공휴일 여부 계산"""
    cal = KoreanLunarCalendar()
    cal.setLunarDate(year, lunar_month, lunar_day, False)
    main_day = date(cal.solarYear, cal.solarMonth, cal.solarDay)
    three_days = [main_day - timedelta(days=1), main_day, main_day + timedelta(days=1)]

    kr_hol = get_kr_holidays([year])
    weekend_overlap = sum(1 for d in three_days if d.weekday() >= 5)  # 토(5), 일(6)
    has_substitute = any(
        (d in kr_hol) and ("대체" in kr_hol.get(d, ""))
        for d in [main_day + timedelta(days=2), main_day + timedelta(days=3)]
    )
    # 앞뒤 주말·공휴일까지 연결된 실제 최장 연휴 길이 계산
    span_start, span_end = three_days[0], three_days[-1]
    while (span_start - timedelta(days=1)).weekday() >= 5 or (span_start - timedelta(days=1)) in kr_hol:
        span_start -= timedelta(days=1)
    while (span_end + timedelta(days=1)).weekday() >= 5 or (span_end + timedelta(days=1)) in kr_hol:
        span_end += timedelta(days=1)

    return {
        "main_date": main_day.isoformat(),
        "solar_month": main_day.month,
        "weekend_overlap_days": weekend_overlap,
        "has_substitute_holiday": has_substitute,
        "connected_break_days": (span_end - span_start).days + 1,
    }

def get_month_calendar_metrics(year: int, month: int) -> Dict[str, Any]:
    """단월 달력일수, 영업일수, 평일 공휴일, 선거일, 최장 연휴 계산"""
    kr_hol = get_kr_holidays([year])
    num_days = calendar.monthrange(year, month)[1]
    all_days = [date(year, month, d) for d in range(1, num_days + 1)]

    weekend_days = 0
    weekday_holidays = []
    election_days = []
    max_streak, cur_streak = 0, 0

    for d in all_days:
        is_weekend = d.weekday() >= 5
        hol_name = kr_hol.get(d)
        is_off = is_weekend or (hol_name is not None)

        if is_weekend:
            weekend_days += 1
        elif hol_name is not None:
            weekday_holidays.append({"date": d.isoformat(), "name": hol_name})

        if hol_name and ("선거" in hol_name or "Election" in hol_name):
            election_days.append({"date": d.isoformat(), "name": hol_name})

        cur_streak = cur_streak + 1 if is_off else 0
        max_streak = max(max_streak, cur_streak)

    biz_days = num_days - weekend_days - len(weekday_holidays)
    return {
        "year_month": f"{year}-{month:02d}",
        "calendar_days": num_days,
        "weekend_days": weekend_days,
        "weekday_holiday_count": len(weekday_holidays),
        "weekday_holidays": weekday_holidays,
        "business_days": biz_days,
        "max_consecutive_off_days": max_streak,
        "election_days": election_days,
        "macro_events": MACRO_EVENTS.get((year, month), []),
    }

def compare_month_calendar(year: int, month: int) -> Dict[str, Any]:
    """당월 vs 전년 동월(YoY) 및 전월(MoM) 캘린더 차이 + 명절 월 이동 자동 판별"""
    curr = get_month_calendar_metrics(year, month)
    py = get_month_calendar_metrics(year - 1, month)
    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    pm = get_month_calendar_metrics(prev_y, prev_m)

    # 설(1~2월), 추석(9~10월) 월 이동 판정
    lunar_shift_pair, lunar_shift_name = None, None
    curr_lunar_m, py_lunar_m = None, None
    lunar_detail = {}

    if month in (1, 2):
        c_seol, p_seol = get_lunar_holiday_info(year, 1, 1), get_lunar_holiday_info(year - 1, 1, 1)
        lunar_detail = {"curr": c_seol, "py": p_seol}
        if c_seol["solar_month"] != p_seol["solar_month"]:
            lunar_shift_pair, lunar_shift_name = "1~2월 합산", "설날"
            curr_lunar_m, py_lunar_m = c_seol["solar_month"], p_seol["solar_month"]
    elif month in (9, 10):
        c_chu, p_chu = get_lunar_holiday_info(year, 8, 15), get_lunar_holiday_info(year - 1, 8, 15)
        lunar_detail = {"curr": c_chu, "py": p_chu}
        if c_chu["solar_month"] != p_chu["solar_month"]:
            lunar_shift_pair, lunar_shift_name = "9~10월 합산", "추석"
            curr_lunar_m, py_lunar_m = c_chu["solar_month"], p_chu["solar_month"]

    return {
        "curr": curr,
        "py": py,
        "yoy_biz_days_diff": curr["business_days"] - py["business_days"],
        "yoy_cal_days_diff": curr["calendar_days"] - py["calendar_days"],
        "mom_biz_days_diff": curr["business_days"] - pm["business_days"],
        "mom_cal_days_diff": curr["calendar_days"] - pm["calendar_days"],
        "lunar_shift_pair": lunar_shift_pair,
        "lunar_shift_name": lunar_shift_name,
        "curr_lunar_month": curr_lunar_m,
        "py_lunar_month": py_lunar_m,
        "lunar_detail": lunar_detail,
        "major_events_curr": [e["name"] for e in curr["election_days"]] + curr["macro_events"],
        "major_events_py": [e["name"] for e in py["election_days"]] + py["macro_events"],
    }
```

---

## 3. 12개월 데이터 기반 일평균 보정(Daily Run-rate) & 휴일 상관성 산출 + LLM 컨텍스트 JSON

### 3.1 12개월 소표본에서 안전하게 쓰는 2가지 수학 공식 (과적합·환각 방지)

12개월($N=12$) 데이터에 다중회귀나 복잡한 계절 분해를 적용하면 자유도가 부족해 엉뚱한 계수가 나옵니다. 1주 프로토타입에서는 아래 **2가지 결정론적 계산**이 가장 정확하고 임원 설득력도 높습니다.

#### ① 총액 갭의 완벽한 2요인 분해 (Calendar Effect + Pure Run-rate Effect)
기준 기간(전년 동월 또는 전월) 금액 $V_0$, 일수 $D_0$와 당월 금액 $V_1$, 일수 $D_1$에 대해 일평균을 $r_0 = V_0 / D_0$, $r_1 = V_1 / D_1$로 두면 총액 차이 $V_1 - V_0$는 **잔차 0으로 정확히 두 요인으로 분해**됩니다.

$$V_1 - V_0 = \underbrace{r_0 \times (D_1 - D_0)}_{\text{① 일수(캘린더) 효과}} + \underbrace{(r_1 - r_0) \times D_1}_{\text{② 순수 일평균(기저) 효과}}$$

- **실무 위력**: 예를 들어 B2B 매출이 전년 동월 대비 `-3.0억원(-3.0%)` 감소했는데, 위 분해 결과 **일수 효과 `-9.5억원`(영업일 -2일)** + **순수 일평균 효과 `+6.5억원`(+7.2%)**로 나온다면, *"외형상 역성장처럼 보이나 일평균 기준으로는 견조한 성장세"*라는 결론을 100% 숫자 근거로 제시할 수 있습니다.

#### ② 12개월 휴일/영업일수 민감도 (추세 제거 잔차 기반 Spearman $\rho$ + 신뢰도 게이트)
12개월 동안 매출이 꾸준히 우상향(추세)할 때 원액과 영업일수의 상관을 구하면 가짜 상관이 나옵니다. 따라서 **`3개월 이동평균 대비 괴리율(Detrended Residual)`**과 **`월별 영업일수(또는 휴일수)`** 간의 **Spearman 순위상관계수($\rho$)**를 계산하고, **`|ρ| >= 0.55` AND `p_value < 0.06`**일 때만 유효 신호로 인정합니다.

```python
import numpy as np
from decimal import Decimal, ROUND_HALF_UP
from scipy.stats import spearmanr
from typing import List, Dict, Any

def decompose_daily_run_rate(
    curr_val: Decimal, curr_days: int,
    base_val: Decimal, base_days: int,
) -> Dict[str, Any]:
    """총액 증감을 일수(캘린더) 효과와 순수 일평균 효과로 잔차 0 분해"""
    q = lambda x: x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    r0 = base_val / Decimal(base_days)
    r1 = curr_val / Decimal(curr_days)
    total_gap = curr_val - base_val
    calendar_effect = r0 * Decimal(curr_days - base_days)
    pure_run_rate_effect = (r1 - r0) * Decimal(curr_days)  # calendar + pure == total_gap 보장
    run_rate_pct = ((r1 - r0) / r0 * Decimal("100")) if r0 != 0 else Decimal("0")

    return {
        "curr_daily_avg": float(q(r1)),
        "base_daily_avg": float(q(r0)),
        "daily_avg_yoy_pct": float(q(run_rate_pct)),
        "total_gap_krw_100m": float(q(total_gap)),
        "calendar_days_effect_krw_100m": float(q(calendar_effect)),
        "pure_run_rate_effect_krw_100m": float(q(pure_run_rate_effect)),
    }

def compute_12m_day_sensitivity(
    monthly_values: List[float],   # 최근 12개월 실적
    monthly_day_counts: List[int], # 최근 12개월 영업일수 (또는 연휴/휴일수)
) -> Dict[str, Any]:
    """12개월 소표본 안전 상관성: 중앙이동평균으로 추세 제거 후 Spearman ρ + 신뢰도 게이트"""
    vals = np.array(monthly_values, dtype=float)
    days = np.array(monthly_day_counts, dtype=float)
    # 간단한 추세 제거: 직전/당월/익월 3점 이동평균 대비 비율 (양 끝단은 2점 평균)
    trend = np.convolve(np.pad(vals, 1, mode="edge"), np.ones(3) / 3, mode="valid")
    detrended_pct = (vals - trend) / np.where(trend == 0, 1.0, trend)

    rho, p_val = spearmanr(detrended_pct, days)
    if np.isnan(rho):
        rho, p_val = 0.0, 1.0

    is_significant = (abs(rho) >= 0.55) and (p_val < 0.06)
    direction = "POSITIVE" if rho > 0 else "NEGATIVE"

    return {
        "sample_months": len(monthly_values),
        "spearman_rho": round(float(rho), 3),
        "p_value": round(float(p_val), 3),
        "reliability_gate": "SIGNIFICANT" if is_significant else "INSUFFICIENT_EVIDENCE",
        "interpretation": (
            f"최근 12개월 추세 제거 기준 일수 변화와 {'양(+)' if direction == 'POSITIVE' else '음(-)'}의 유의한 상관 확인"
            if is_significant
            else "12개월 기준 통계적 유의성 부족(일수 상관을 단정적으로 서술 금지)"
        ),
    }
```

---

### 3.2 LLM 컨텍스트 주입용 JSON 구조 예시 (0% 환각 슬롯 바인딩 연계)

아래 JSON은 **2026년 9월(추석이 2025년 10월 → 2026년 9월로 이동)** 시점의 `B2B 기업인프라 매출`과 `해외 로밍 매출`을 분석할 때 Python이 생성해 LLM에게 넘기는 실제 페이로드입니다.

```json
{
  "report_month": "2026-09",
  "calendar_context": {
    "curr_business_days": 19,
    "py_business_days": 22,
    "yoy_biz_days_diff": -3,
    "lunar_shift_alert": {
      "is_shifted": true,
      "holiday_name": "추석",
      "py_month": "2025-10 (최장 7일 연휴)",
      "curr_month": "2026-09 (4일 연휴, 9/24~27)",
      "recommended_combined_window": "9~10월 합산"
    },
    "major_events_curr": ["아이치-나고야 아시안게임", "플래그십 스마트폰(iPhone) 신규 출시 시즌"],
    "major_events_py": []
  },
  "account_analyses": [
    {
      "account_id": "REV_B2B_INFRA",
      "account_name": "B2B 기업인프라 매출",
      "calendar_profile": "BIZ_DAY_SENSITIVE",
      "baseline_recommendation": {
        "primary_baseline": "COMBINED_MONTH_YOY (9~10월 합산)",
        "secondary_baselines": ["WORKING_DAY_RUN_RATE", "VS_PLAN"],
        "avoid_baselines": ["SINGLE_MONTH_YOY", "VS_PREV_ESTIMATE_ONLY"],
        "rule_reasons": [
          "추석 소재 월이 10월에서 9월로 이동하여 단월 YoY 비교 시 영업일(-3일) 착시 발생",
          "영업일수 일평균 보정 기준 병행 및 10월 실적 확정 후 9~10월 합산 YoY 재검증 권고"
        ]
      },
      "daily_run_rate_decomposition": {
        "basis": "WORKING_DAY_YOY",
        "curr_val_100m": 182.4,
        "py_val_100m": 198.0,
        "total_yoy_gap_100m": -15.6,
        "calendar_days_effect_100m": -27.0,
        "pure_run_rate_effect_100m": 11.4,
        "curr_daily_avg_100m": 9.60,
        "py_daily_avg_100m": 9.00,
        "daily_avg_yoy_pct": 6.67
      },
      "sensitivity_12m": {
        "metric_tested": "business_days",
        "spearman_rho": 0.68,
        "p_value": 0.015,
        "reliability_gate": "SIGNIFICANT"
      },
      "bound_slots": {
        "B2B_YOY_GAP": "-15.6억원",
        "B2B_CAL_EFFECT": "-27.0억원",
        "B2B_PURE_EFFECT": "+11.4억원",
        "B2B_DRR_YOY_PCT": "+6.7%",
        "B2B_BIZ_DIFF": "-3일"
      }
    }
  ]
}
```

> [!TIP]
> **LLM 프롬프트 안전장치**: 위 JSON에서 `reliability_gate == "INSUFFICIENT_EVIDENCE"`인 계정은 프롬프트 시스템 지시문에 *"reliability_gate가 INSUFFICIENT_EVIDENCE인 경우 '영업일수/휴일과 상관관계가 있다'는 표현을 절대 사용하지 말라"*고 명시해 소표본 과해석을 막습니다.

---

## 4. OpenDART 공시 MD&A 기반 현실감 있는 합성 소명 시나리오 제작 팁

프로토타입 시연에서 *"매출이 줄어서 영업이익이 감소함"* 같은 밋밋한 더미 데이터는 경영기획실 담당자의 공감을 얻지 못합니다. **OpenDART의 실제 통신·미디어·IT 기업 분기/사업보고서(`IV. 이사의 경영진단 및 분석의견`) 어휘**를 추출해 아래 5가지 팁대로 합성 소명을 생성하면 실전과 구분되지 않는 시나리오를 2시간 안에 만들 수 있습니다.

### 4.1 OpenDART 공시 참고 대상 & 실제 MD&A 핵심 어휘 사전

| 대상 기업군 | OpenDART 핵심 참고 섹션 | 실제 MD&A 빈출 변동 사유 어휘 (매출 / OpEx) |
| :--- | :--- | :--- |
| **통신 3사** (SKT, KT, LGU+) | 사업보고서 `IV. 이사의 경영진단` + IR Factbook | **매출:** `5G 보급률 안정화`, `MNO/MVNO 순증`, `ARPU 변동`, `해외 로밍 이용객 증가`, `AIDC(AI 데이터센터) 가동률 상승`, `B2B 전용회선/클라우드 수주`<br>**비용:** `IFRS 15 판매수수료(선급비용) 상각`, `플래그십 단말 출시 마케팅비`, `5G 설비 감가상각 안정화 vs IDC 서버 감가 증가`, `전력료/네트워크 운용비`, `임단협 소급분`, `희망퇴직 일회성 기저효과` |
| **플랫폼·IT 구독** (네이버, 카카오) | 분기보고서 `II. 사업의 내용` + `IV. MD&A` | **매출:** `서치플랫폼/디스플레이 광고(DA) 단가`, `톡비즈 메시지 발송량`, `커머스 거래액(GMV) 및 멤버십 구독료`, `수수료율 개편`<br>**비용:** `GPU 클러스터/데이터센터 감가상각 및 임차료`, `생성형 AI 인프라 운영비`, `파트너/플랫폼 지급수수료`, `비핵심 사업 효율화` |
| **미디어·콘텐츠** (CJ ENM, 스튜디오드래곤, KT스튜디오지니) | 사업보고서 `IV. MD&A` (부문별 손익) | **매출:** `OTT 오리지널 동시방영/리쿱(Recoup)율`, `IPTV VOD/홈쇼핑 송출수수료`, `TV 광고 경기 둔화`, `스포츠 중계권 구독 유입`<br>**비용:** `콘텐츠 제작원가(무형자산) 상각비`, `대형 텐트폴 방영 편수 집중`, `글로벌 스포츠 중계권료 안분 인식` |

### 4.2 합성 소명 시나리오를 "진짜 대기업 실무처럼" 만드는 5가지 팁

1. **공시 문어체 → 현장 실무자 개조식/약어체로 톤 변환**
   - ❌ 공시체: *"당사는 2026년 9월 추석 연휴로 인한 출국자 수 증가에 힘입어 로밍 매출이 전년 대비 확대되었습니다."*
   - ✅ 실무 소명체: *"9월 추석 연휴 해외 출국자 급증 + 자사 로밍 프로모션 효과로 로밍 매출 계획 상회(전년엔 추석이 10월이라 YoY 크게 튀어 보임)"*
2. **캘린더 착시(False Alarm) 케이스를 반드시 20~30% 섞기**
   - 단월 YoY로는 `-8%` 급감처럼 보이지만, 실제로는 **영업일수 -3일 / 추석 월 이동** 때문이고 일평균 보정 시 `+6.7%` 성장인 시나리오를 넣으면, 파이프라인의 **비교 기준 제안 & 일평균 보정 가치**가 극적으로 드러납니다.
3. **M:N 복합 인과(1개 이벤트 → 매출 + 비용 동시 변동) 시나리오 포함**
   - 예: *"9월 아이폰 신규 출시 대응으로 단말 매출은 계획 초과했으나, 초반 판매장려금·프로모션 집행으로 마케팅비도 동반 초과(단, 일부 수수료는 IFRS 15 기준 이연 상각)"* → 매출 셀(유리) + 마케팅비 셀(불리) 동시 매핑 테스트.
4. **전사 공통 이슈(3개 사업부 분산) vs 국소 이슈(1개 사업부 내 3개 팀) 대조군 설계**
   - **전사 공통 이슈 예시:** `무선사업부`, `미디어사업부`, `AIDC사업부` 3곳이 각기 다른 말로 *"GPU 서버 증설 및 IDC 전력료 인상"*을 소명 → 클러스터링 + HHI 판별로 `ENTERPRISE_COMMON` 탐지 검증.
   - **국소 이슈 함정 예시:** `엔터프라이즈사업부` 산하 3개 팀(`금융영업팀`, `공공영업팀`, `제조영업팀`)이 모두 *"추석 연휴로 고객사 검수 지연"* 소명 → 건수는 3건이지만 `division_id`가 1개라 `DIVISION_LOCAL_MAJOR`로 정확히 걸러내는지 검증.
5. **실무 노이즈(모호한 소명 + 오타/비공식 숫자) 10% 의도적 혼입**
   - 예: *"일부 비용 선집행 및 내부 정산 반영, 세부 확인 중"* → `#미분류_보완필요` 라우팅 및 Post-check 검증 테스트용.

### 4.3 현실감 있는 합성 소명 생성용 1-Shot 프롬프트 (OpenDART 어휘 주입)

```python
SYNTHETIC_COMMENTARY_PROMPT = """
당신은 한국 대형 통신·미디어·IT 기업(SKT/KT/네이버 성격)의 사업부별 경영관리 담당자입니다.
아래 주어진 [월별 캘린더 사실]과 [갭 셀 수치]를 보고, 실제 경영기획실 월간 마감 시트에 올라오는 것처럼
짧고 현실감 있는 비정형 소명 텍스트(1~2문장, 한국어 개조식/실무 약어 혼용)를 JSON으로 생성하세요.

[반드시 반영할 실무 어휘 풀 (OpenDART 통신·미디어·IT MD&A 기반)]
- 매출: 5G/MVNO 순증, ARPU, 로밍 이용객, AIDC 가동률, B2B SI 검수 이연, OTT 구독/광고 단가, 플래그십 단말 출시
- 비용: 판매수수료(IFRS 15 이연 상각), GPU/클라우드 인프라 증설, IDC 전력료, 콘텐츠 상각비, 스포츠 중계권료, 임단협 소급분, 외주 공수

[시나리오 배합 규칙 (총 30건)]
1. 전사 공통 이슈 2개(각 3개 이상 사업부에 걸쳐 서로 다른 표현으로 분산 작성: 예-GPU/전력료, 추석 연휴 영향)
2. 단일 사업부 국소 함정 1개(같은 사업부 산하 3개 팀이 동일 사유 작성)
3. M:N 복합 소명 5건(소명 1건이 매출 셀과 비용 셀에 동시 연결)
4. 불량/모호 소명 3건(원인 불명확 → 시스템의 보완 요청 라우팅 테스트용)
5. 주의: 소명 본문에 정확한 숫자는 가급적 생략하거나 "일부/소폭" 등 정성 표현 위주로 작성하되, 2~3건에만 담당자 추정 비공식 숫자(예: "약 3건 지연")를 섞어 환각 방지 필터를 테스트할 것.
"""
```

---

## 5. 기존 1장 요약 리포트 파이프라인과의 통합 체크리스트 (1주 스프린트)

| 추가 모듈 | 연동 지점 (기존 설계서 기준) | 예상 구현 공수 |
| :--- | :--- | :---: |
| `kr_calendar.py` (`holidays` + `korean-lunar-calendar`) | Day 1 `fact_engine.py` 앞단에 연결 | **0.5일** |
| `baseline_recommender.py` (5단계 Decision Tree) | Day 1 `fact_engine.py` 내 리포트 ②번 섹션 룰 엔진으로 탑재 | **0.5일** |
| `daily_run_rate.py` (2요인 분해 + 12M Spearman 게이트) | Day 1 `BoundSlot` 생성기에 `*_CAL_EFFECT`, `*_PURE_EFFECT` 슬롯 추가 | **0.5일** |
| `synthetic_data_gen.py` (OpenDART MD&A 어휘 기반 30~50건 생성) | Day 5 End-to-End 검증용 시나리오 셋(2025년 9~10월 vs 2026년 9~10월 추석 이동 포함) | **0.5일** |
