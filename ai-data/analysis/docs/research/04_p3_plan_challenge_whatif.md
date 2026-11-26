## 핵심 결정 요약 & 목차(TOC)
> 참고 설계(비확정). 충돌 시 `AGENTS.md`·`contracts.py`(확정 계약) 우선 — 이 문서를 근거로 확정 계약·코드를 바꾸지 않는다. 통째로 읽지 말고 아래 라인 범위만 부분 열람한다(라인은 이 파일 기준). 코드 예시의 float·억원은 천원 `int` + 비율 `Decimal`로 바꿔 이식한다.

- **범위**: 차년도 Plan 적정성 검증(P3). Plan→Do/See 폐루프 = 경량 Baseline → Fact vs Assumption 분리 → Red Flags 10종 → What-if → `KeyFactor Registry`로 연도 중 갭 소명과 연결.
- **모델 분기(과적합 방지)**: N≥18 & Adj R²≥0.45 → 선형+1차 Fourier OLS(4모수), 12≤N<18 & ≥0.40 → 선형(2모수), Adj R²<0.40 → 최근 6개월 중앙값 ±1.5·MAD(80%)/2.0·MAD(95%). 밴드는 예측구간(`obs_ci`), 기울기 감쇠 0.7(코드 예시 0.75).
- **이상 패턴 임계(주의/경고)**: 연간 총액 이탈 ±5%/±8%, 밴드 이탈 80% PI ≥3개월 / 95% PI ≥2개월, 하키스틱 ΔQ4 비중 ≥+3.0/+5.0%p, 1월 절벽 ≤0.88/0.82, 12월 털기 ≥1.20/1.30.
- **Fact vs Assumption**: `BasisType` 7종(확정 사실 3 + 가정 4). `is_assumption=true`만 `KeyFactorRecord`로 저장, `impact_months`·계정으로 월별 소명과 자동 연결.
- **Red Flags TOP 10(RF-01~10)**: 샌드배깅(≤−5%) · 비용 패딩 · 하키스틱(Q4 ≥+4%p) · 전년 일회성 미제거 · 캘린더 미반영 · 12월 털기(≥125%) · 1월 절벽(≤85%) · 비용 선반영(OpEx H1 ≥53% & 매출 H1 ≤47%) · 매출-변동비 비동조 · Fact 부재. 질문은 Python 슬롯 `[[...]]` 바인딩.
- **What-if 레버 4개**: `target_scope`·`period_scope`·`adjustment_action`(% / 금액 / 스냅 `SNAP_BAU`·`STRIP_ONEOFF`·`SMOOTH_HOCKEY_STICK`)·`auto_var_opex_link`. Plan만 조정, Actual 수정·PQ 분해 배제.
- **주의**: 코드 예시는 `statsmodels`(requirements 미포함, 의존성 추가는 사람 확인). `AGENTS.md` 3장 제외·보류 범위(목표 미달 보완 계획·PQ 분해)와 겹치는 기능은 구현하지 않는다.

| 섹션 | 라인 | 핵심 내용 (소절 시작 라인) |
| --- | --- | --- |
| §0 폐루프 구조 | 26–38 | Plan ↔ Do/See 아키텍처 |
| §1 시계열 적정성 | 40–172 | Adj R² 게이트 · 예측구간 · 임계값 — 모델 분기 L44 · 이상 패턴 4종 L58 · `plan_baseline_validator.py` L67 |
| §2 Fact·Red Flags | 174–228 | `KeyFactorRecord` · 챌린지 질문 템플릿 — Fact vs Assumption L176 · TOP 10 L211 |
| §3 What-if | 230–342 | 시나리오 입출력 · 3분 데모 동선 — 4개 레버 L234 · JSON 스키마 L245 · UI 와이어프레임 L312 |

# 대기업 FP&A 차년도 경영계획(Plan) 적정성 검증 · 챌린지 질문 · What-if 시뮬레이터 설계서

> [!IMPORTANT]
> 본 설계서는 **12~24개월 짧은 월별 시계열**과 **딥러닝 없는 경량 통계 + 상용 LLM**을 전제로, 연말·연초 사업부 경영계획 검증(Plan)에서 도출한 핵심 가정(`KeyFactor`)을 연도 중 월별 갭 분석(Do/See)까지 일관 추적할 수 있도록 구현 난이도가 낮고 데모 설득력이 높은 패턴 위주로 정리했습니다.

---

## 0. Plan ↔ Do/See 일관 추적 아키텍처 (Closed-Loop FP&A)

```mermaid
flowchart LR
    A["사업부 차년도 계획 업로드<br/>(월별 매출·OpEx + 근거 텍스트)"] --> B["1. 경량 시계열 Baseline<br/>(OLS+Fourier, R² 게이트, 캘린더)"]
    A --> C["2. Fact vs Assumption 분리<br/>(LLM Structured Output → KeyFactor DB)"]
    B --> D["3. Red Flags TOP 10 판정<br/>(Python 룰 엔진 + 챌린지 질문 생성)"]
    C --> D
    D --> E["4. What-if 시뮬레이터<br/>(계획 매출·OpEx 조정 & 원클릭 Snap)"]
    E -->|"확정 Plan & KeyFactor 저장"| F["연도 중 Do/See 모듈<br/>(월별 갭 소명 시 가정 변화 자동 대조)"]
```

---

## 1. 12~24개월 짧은 월별 시계열 적정성 탐지 경량 통계 기법

데이터가 **12~24개(1~2년)**뿐인 월별 시계열에 SARIMA·Prophet·11개 월별 더미 회귀를 쓰면 자유도 부족으로 100% 과적합됩니다. 실무에서는 **파라미터 수를 2~4개로 제한한 OLS(선형 추세 + 1차 Fourier 계절성)**에 **`Adjusted R²` 신뢰도 게이트**와 **예측 구간(Prediction Interval)**을 결합하는 것이 가장 안전하고 설득력이 높습니다.

### 1.1 데이터 길이 & 적합도(`Adjusted R²`) 기반 3단계 모델 분기

| 조건 | 채택 Baseline 모델 | 파라미터 수 | 밴드(이탈 허용 구간) 산출 방식 |
| :--- | :--- | :---: | :--- |
| **`N >= 18개월`** AND **`Adj R² >= 0.45`** | `y = β0 + β1·t + β2·sin(2πt/12) + β3·cos(2πt/12)` (선형 추세 + 1차 계절성 OLS) | 4개 | **80% / 95% Prediction Interval (`obs_ci`)** |
| **`12 <= N < 18개월`** AND **`Adj R² >= 0.40`** | `y = β0 + β1·t` (단순 선형 추세) + *(선택)* 캘린더 일수 보정 | 2개 | **80% / 95% Prediction Interval (`obs_ci`)** |
| **`Adj R² < 0.40`** *(변동성 크고 추세 미약)* | **회귀 추세 폐기 → 최근 6개월 중앙값(또는 평균) 정적 Baseline** *(기울기 0)* | 1개 | **중앙값 ± 1.5·MAD / ± 2.0·MAD** (이상치 강건) |

> [!TIP]
> **왜 `mean_ci`가 아니라 `obs_ci`(Prediction Interval)를 써야 하는가?**
> 평균 신뢰구간(`mean_ci`)은 매우 좁아 정상적인 월별 변동도 전부 이상치로 오탐합니다. 개별 미래 월의 변동성을 반영한 **예측 구간(`obs_ci`)**을 써야 기획실이 납득할 수 있는 적정 밴드(80% 주의 / 95% 경고)가 그려집니다. 또한 **1년 이상 외삽 시 추세 폭주를 막기 위해 기울기 감쇠(`damped_slope = 0.7 * β1`)**를 적용하는 것이 FP&A 실무 팁입니다.

---

### 1.2 핵심 이상 패턴 4종 정량 탐지 공식 (과대·과소·하키스틱·절벽)

| 탐지 항목 | Python 정량 지표 | 주의(Amber) | 경고(Red) |
| :--- | :--- | :---: | :---: |
| **1. 연간 총액 이탈 (샌드배깅/패딩)** | `(차년도 Plan 총합 - BAU Baseline 총합) / BAU Baseline 총합` | `±5%` 초과 | `±8%` 초과 |
| **2. 월별 밴드 이탈 (Out-of-Band)** | 월별 Plan이 예측 구간(`obs_ci`)을 벗어난 개월 수 | 80% PI 이탈 `>= 3개월` | 95% PI 이탈 `>= 2개월` |
| **3. 하키스틱 지수 (Hockey-Stick)** | `ΔQ4비중 = Plan Q4비중 - 과거 Q4비중` 또는 `Δ(H2/H1)` | `ΔQ4 >= +3.0%p` | `ΔQ4 >= +5.0%p` (또는 `ΔH2/H1 >= +0.15`) |
| **4. 1월 절벽 / 12월 예산 털기** | `Jan_Cliff = 차년 1월 Plan / 당년 Q4 월평균` / `Dec_Flush = 차년 12월 OpEx / 1~11월 평균` | `Jan_Cliff <= 0.88` 또는 `Dec_Flush >= 1.20` | `Jan_Cliff <= 0.82` 또는 `Dec_Flush >= 1.30` |

### 1.3 바로 실행 가능한 경량 Python 코드 (`plan_baseline_validator.py`)

```python
import numpy as np
import statsmodels.api as sm
from typing import List, Dict, Any

def validate_next_year_plan(
    hist_values: List[float],    # 과거 12~24개월 월별 실적 (순서대로)
    plan_12m: List[float],       # 차년도 1~12월 사업부 계획 (12개)
    account_type: str = "REVENUE",  # "REVENUE" | "OPEX"
    damping_factor: float = 0.75,   # 추세 과다 외삽 방지 감쇠 계수
) -> Dict[str, Any]:
    y = np.array(hist_values, dtype=float)
    plan = np.array(plan_12m, dtype=float)
    n = len(y)
    t_hist = np.arange(n, dtype=float)
    t_fut = np.arange(n, n + 12, dtype=float)

    def make_X(t: np.ndarray, use_fourier: bool) -> np.ndarray:
        cols = [np.ones_like(t), t]
        if use_fourier:
            cols.extend([np.sin(2 * np.pi * t / 12.0), np.cos(2 * np.pi * t / 12.0)])
        return np.column_stack(cols)

    use_fourier = n >= 18
    X_hist = make_X(t_hist, use_fourier)
    ols = sm.OLS(y, X_hist).fit()
    adj_r2 = float(ols.rsquared_adj)
    r2_threshold = 0.45 if use_fourier else 0.40

    # 1) Adjusted R² 신뢰도 게이트
    if adj_r2 >= r2_threshold:
        model_used = "OLS_TREND_FOURIER" if use_fourier else "OLS_LINEAR_TREND"
        X_fut = make_X(t_fut, use_fourier)
        pred_frame_80 = ols.get_prediction(X_fut).summary_frame(alpha=0.20)
        pred_frame_95 = ols.get_prediction(X_fut).summary_frame(alpha=0.05)

        # 기울기 감쇠(Damping) 적용: 과도한 우상향 외삽 방지
        raw_mean = pred_frame_80["mean"].to_numpy()
        slope = float(ols.params[1])
        damping_adj = (1.0 - damping_factor) * slope * np.arange(1, 13)
        baseline = raw_mean - damping_adj
        pi80_lo = pred_frame_80["obs_ci_lower"].to_numpy() - damping_adj
        pi80_hi = pred_frame_80["obs_ci_upper"].to_numpy() - damping_adj
        pi95_lo = pred_frame_95["obs_ci_lower"].to_numpy() - damping_adj
        pi95_hi = pred_frame_95["obs_ci_upper"].to_numpy() - damping_adj
    else:
        # R² 낮을 때 안전한 정적 Fallback (최근 6개월 중앙값 ± MAD 밴드)
        model_used = "FALLBACK_6M_MEDIAN_MAD"
        recent = y[-6:]
        med = float(np.median(recent))
        mad = float(np.median(np.abs(recent - med))) * 1.4826  # 정규분포 환산 σ
        mad = max(mad, abs(med) * 0.05)  # 최소 5% 밴드 보장
        baseline = np.full(12, med)
        pi80_lo, pi80_hi = baseline - 1.28 * mad, baseline + 1.28 * mad
        pi95_lo, pi95_hi = baseline - 1.96 * mad, baseline + 1.96 * mad

    # 2) 핵심 적정성 지표 계산
    plan_total, base_total = float(plan.sum()), float(baseline.sum())
    annual_gap_pct = (plan_total - base_total) / base_total * 100.0 if base_total else 0.0

    breach_80_months = [m + 1 for m in range(12) if plan[m] < pi80_lo[m] or plan[m] > pi80_hi[m]]
    breach_95_months = [m + 1 for m in range(12) if plan[m] < pi95_lo[m] or plan[m] > pi95_hi[m]]

    # 하키스틱(Q4 쏠림), 1월 절벽, 12월 예산 털기
    hist_last_12 = y[-12:]
    hist_q4_share = float(hist_last_12[9:12].sum() / hist_last_12.sum() * 100.0)
    plan_q4_share = float(plan[9:12].sum() / plan_total * 100.0)
    q4_share_diff_pp = plan_q4_share - hist_q4_share

    hist_q4_avg = float(hist_last_12[9:12].mean())
    jan_cliff_ratio = float(plan[0] / hist_q4_avg) if hist_q4_avg else 1.0
    dec_flush_ratio = float(plan[11] / plan[:11].mean()) if plan[:11].mean() else 1.0

    # 3) 자동 Red Flag 판별
    flags = []
    if account_type == "REVENUE" and annual_gap_pct <= -5.0:
        flags.append("RF-01_REVENUE_SANDBAGGING")
    if account_type == "OPEX" and annual_gap_pct >= 5.0:
        flags.append("RF-02_OPEX_PADDING")
    if account_type == "REVENUE" and q4_share_diff_pp >= 4.0:
        flags.append("RF-03_HOCKEY_STICK")
    if account_type == "OPEX" and dec_flush_ratio >= 1.25:
        flags.append("RF-06_DEC_BUDGET_FLUSH")
    if account_type == "REVENUE" and jan_cliff_ratio <= 0.85:
        flags.append("RF-07_JAN_CLIFF_RESET")

    return {
        "model_used": model_used,
        "adj_r2": round(adj_r2, 3),
        "plan_total": round(plan_total, 1),
        "baseline_total": round(base_total, 1),
        "annual_gap_pct": round(annual_gap_pct, 1),
        "q4_share_diff_pp": round(q4_share_diff_pp, 1),
        "jan_cliff_ratio": round(jan_cliff_ratio, 2),
        "dec_flush_ratio": round(dec_flush_ratio, 2),
        "breach_80_months": breach_80_months,
        "breach_95_months": breach_95_months,
        "monthly_baseline": [round(v, 1) for v in baseline],
        "monthly_pi80": [[round(l, 1), round(h, 1)] for l, h in zip(pi80_lo, pi80_hi)],
        "detected_flags": flags,
    }
```

---

## 2. Fact vs Assumption 분리 & FP&A 챌린지 Red Flags TOP 10

### 2.1 `Fact(확정 사실)` vs `Assumption(가정·전제)` 분리 스키마 (Plan → Do/See 추적용)

사업부 계획 근거 문장에서 **"바꿀 수 없는 확정 사실(Fact)"**과 **"기획실이 챌린지하고 연도 중 추적할 가정(Assumption)"**을 분리합니다.

```python
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, Field

class BasisType(str, Enum):
    FACT_CONTRACT = "확정사실_계약수주"      # 기체결 계약, 약정 물량
    FACT_FIXED_COST = "확정사실_고정비감가"  # 기집행 CAPEX 감가, 확정 임단협/인력
    FACT_CALENDAR = "확정사실_캘린더제도"    # 공휴일, 선거, 규제/요율 변경
    ASSUMPTION_DEMAND = "가정_수요물량"      # 미확정 신규 수주, 가입자 순증 가정
    ASSUMPTION_PRICE = "가정_단가할인"       # 판가 인상, 프로모션 할인율 가정
    ASSUMPTION_COST = "가정_비용집행"        # 미확정 채용, 마케팅 예산, 외주 공수 가정
    ASSUMPTION_MACRO = "가정_거시외부"       # 환율, 경기, 경쟁사 대응 가정

class KeyFactorRecord(BaseModel):
    factor_id: str = Field(description="추적 ID (예: KF-2027-B2B-01)")
    basis_type: BasisType
    is_assumption: bool = Field(description="확정 사실이면 false, 검증/추적 대상 가정이면 true")
    target_account: str = Field(description="매출 | 인건비 | 마케팅비 | 외주비 | 인프라비 등")
    impact_months: List[int] = Field(description="영향 월 목록 (예: [9, 10] 또는 [1..12])")
    summary: str = Field(description="핵심 요인 1문장 요약")
    evidence_quote: str = Field(description="사업부 계획서 원문 그대로 발췌")
    bias_signal: str = Field(description="CONSERVATIVE(보수적) | OPTIMISTIC(낙관적) | NEUTRAL")
    challenge_priority: str = Field(description="HIGH | MEDIUM | LOW")
```

> [!NOTE]
> **Plan → Do/See 추적 연결 원리**: 추출된 `is_assumption=true` 항목만 **`KeyFactor Registry`**에 저장합니다. 연도 중 월별 갭이 발생하면, 1~3차 리서치의 월별 소명 분석기가 해당 월(`impact_months`)·계정에 걸려 있던 `factor_id`를 자동 조회해 *"연초에 세운 `KF-2027-B2B-01(Q4 대형 수주 가정)` 전제가 실제 지연되며 갭 발생"*으로 자동 연결합니다.

---

### 2.2 FP&A 챌린지 Red Flags TOP 10 & 부서별 챌린지 질문 템플릿

모든 챌린지 질문은 **Python이 계산한 슬롯(`[[...]]`)을 고정 바인딩(환각 0%)**하고, LLM은 사업부가 쓴 원문 `Assumption` 구절만 자연스럽게 끼워 넣습니다.

| 순위 | Red Flag 코드 | Python 정량 탐지 조건 | 부서별 챌린지 질문 템플릿 (기획실 → 사업부) |
| :-: | :--- | :--- | :--- |
| **1** | **매출 샌드배깅** (`RF-01`) | 매출 Plan 총합이 BAU Baseline 대비 `<= -5%` (또는 80% PI 하단 이탈 `>= 3개월`) | *"과거 추세 기반 BAU 기준선은 `[[BASE_TOTAL]]`이나 귀 부서 계획은 `[[PLAN_TOTAL]]`(`[[GAP_PCT]]`)으로 낮게 편성되었습니다. `'[[QUOTE]]'` 가정 외에 시장 역성장을 뒷받침할 확정 Fact가 있는지, 상향 여력을 재검토해 주세요."* |
| **2** | **비용 패딩 / Base Creep** (`RF-02`) | OpEx 증가율이 매출 증가율보다 `+3%p` 이상 높거나, BAU 대비 `>= +5%` | *"매출은 `[[REV_YOY]]` 성장이나 `[[ACCT_NAME]]`은 `[[OPEX_YOY]]` 증액 편성되었습니다. 관성적 증액이 아닌 신규 ROI가 검증된 증분 항목만 남기고 `[[BASE_TOTAL]]` 수준으로 재산정 검토 바랍니다."* |
| **3** | **하키스틱 (Q4 쏠림)** (`RF-03`) | 차년도 Q4 매출 비중이 과거 대비 `>= +4%p` 상승 (상반기 저조·하반기 급등) | *"연간 매출의 `[[PLAN_Q4_SHARE]]`가 Q4에 집중(전년비 `[[Q4_DIFF_PP]]`)되어 있습니다. Q4 반등을 일으킬 구체적 마일스톤(계약·출시일)을 제시하고, 상반기 부진 시 비용 감축 트리거를 명시해 주세요."* |
| **4** | **작년 일회성 미제거** (`RF-04`) | 전년도 소명 DB에서 `ONE_OFF` 태그가 붙었던 OpEx 금액이 차년도 Plan에서 차감되지 않음 | *"전년도 실적에 포함된 비경상 일회성 비용(`[[PY_ONEOFF_DESC]]`, `[[PY_ONEOFF_AMT]]`)이 차년도 `[[ACCT_NAME]]` 베이스에 그대로 잔존해 있습니다. 일회성 제거 시 `[[STRIPPED_BASE]]` 기준 적정성을 소명해 주세요."* |
| **5** | **캘린더·외부 이벤트 미반영** (`RF-05`) | 차년도 설/추석 월 이동 또는 영업일수 `±2일`·선거/스포츠 행사가 있는데 월 배분이 전년과 동일(또는 평탄) | *"차년도 `[[SHIFT_MONTH]]`은 `[[EVENT_NAME]]`(영업일 `[[BIZ_DIFF]]`) 영향이 확정되어 있으나 월별 계획에 반영되지 않았습니다. 로밍·광고·B2B 검수 시점 이동을 반영한 월별 리페이싱(Rephasing)이 필요합니다."* |
| **6** | **12월 예산 털기** (`RF-06`) | 차년도 12월 OpEx가 1~11월 월평균 대비 `>= 125%` (과거 12월 계절성 초과) | *"12월 `[[ACCT_NAME]]`이 월평균 대비 `[[DEC_RATIO]]`로 급증 편성되어 있습니다. 연말 확정 계약(Fact) 외의 버퍼성 예산은 제외해 주세요."* |
| **7** | **1월 절벽 리셋** (`RF-07`) | 차년도 1월 매출이 당년 Q4 월평균(Run-rate) 대비 `<= 85%` (비계절성 계정) | *"당년 4분기 월평균 매출은 `[[Q4_AVG]]`이나 차년도 1월 계획은 `[[JAN_PLAN]]`(`[[CLIFF_PCT]]`)으로 급락합니다. 연초 목표 허들을 낮추는 리셋이 아닌 구조적 이탈 사유가 있는지 확인 바랍니다."* |
| **8** | **비용 선반영·매출 후반영** (`RF-08`) | OpEx H1 비중 `>= 53%` 이면서 매출 H1 비중 `<= 47%` (상반기 OPM 급락) | *"비용은 상반기에 `[[OPEX_H1_SHARE]]` 선배정했으나 연동 매출은 하반기에 `[[REV_H2_SHARE]]` 집중되어 상반기 영업이익이 크게 훼손됩니다. 비용 집행 시점을 매출 가시화 시점과 연동(Gate-keeping)할 수 있는지 검토 바랍니다."* |
| **9** | **매출-변동비 비동조** (`RF-09`) | 매출 Plan은 감소(`<= -2%`)하는데 변동성 비용(마케팅·외주·수수료)은 증가(`>= +3%`) | *"매출은 `[[REV_YOY]]` 축소 계획임에도 변동성 비용인 `[[ACCT_NAME]]`은 `[[OPEX_YOY]]` 증가합니다. 비용 효율 악화 사유와 매출 연동 상한선(Cap)을 제시해 주세요."* |
| **10** | **Fact 부재 / 전사 가정 충돌** (`RF-10`) | 근거 내 `Fact` 비율 `0%` 또는 타 사업부와 거시 가정(환율·성장률) 방향 상충 | *"제출된 근거가 모두 미확정 가정(`Assumption`)으로만 구성되어 있으며, 타 사업부(예: `[[OTHER_BU]]`)의 전사 거시 전제와 상충합니다. 기획실 표준 가이드라인 기준으로 재정합해 주세요."* |

---

## 3. 계획값(매출·OpEx) 전용 What-if 시뮬레이터 최소 변수 & UI/JSON 설계

PQ 분해(단가×수량)나 과거 실적값(Actual) 수정을 배제하고, **경영기획실 담당자가 차년도 계획(Plan) 매출·OpEx만 즉석에서 조정하며 전사/부서 영업이익과 갭 변화를 확인**할 수 있는 최소·고임팩트 설계입니다.

### 3.1 데모 설득력을 극대화하는 4가지 최소 입력 레버 (Control Levers)

| # | 입력 변수 | UI 컨트롤 | 설명 및 데모 시연 포인트 |
| :-: | :--- | :--- | :--- |
| 1 | **`target_scope`** | 드롭다운 (`전사` / `특정 사업부` / `매출 or OpEx 계정`) | 예: `엔터프라이즈사업부 × 매출액`, `미디어사업부 × 마케팅비` |
| 2 | **`period_scope`** | 칩 버튼 (`연간` / `H1` / `H2` / `Q1~Q4` / `특정 월`) | 예: 하키스틱 완화 시 `Q4`만 조정, 추석 이동 시 `9~10월`만 조정 |
| 3 | **`adjustment_action`** | 탭 전환: ① **`%` 슬라이더(`-20%~+20%`)** ② **금액 입력(`±억원`)** ③ **⚡원클릭 Baseline 스냅** | **데모 킬러 기능 (원클릭 스냅 3종)**:<br>• `SNAP_BAU`: BAU 추세선으로 즉시 보정<br>• `STRIP_ONEOFF`: 작년 일회성 비용 즉시 차감<br>• `SMOOTH_HOCKEY_STICK`: 연간 총액 유지하되 과거 월별 계절성 비율로 평탄화 |
| 4 | **`auto_var_opex_link`** | 토글 스위치 (`OFF` / `ON`) | **선택 옵션**: 매출 계획 조정 시, 해당 사업부의 과거 고정 비율(`var_cost_ratio`, 예: 판매수수료율 12%)만큼 변동 OpEx를 자동 연동할지 선택 (PQ 분해 없이 현실감 확보!) |

---

### 3.2 What-if 시뮬레이터 입출력 JSON 스키마 예시

#### Request JSON (기획실 담당자가 2개 조정 시나리오를 동시 적용)
```json
{
  "scenario_name": "2027_경영계획_1차챌린지_조정안",
  "base_plan_version": "2027_BU_SUBMIT_V1",
  "adjustments": [
    {
      "id": "ADJ-01",
      "division_id": "DIV_ENTERPRISE",
      "metric": "REVENUE",
      "period_scope": "ALL",
      "action_type": "SNAP_BAU",
      "value": null,
      "auto_var_opex_link": true,
      "note": "RF-01 매출 샌드배깅 해소: 과거 BAU 추세선으로 목표 상향 (연동 외주비율 15% 자동 반영)"
    },
    {
      "id": "ADJ-02",
      "division_id": "DIV_MEDIA",
      "metric": "OPEX",
      "account_id": "OPEX_MARKETING",
      "period_scope": "Q4",
      "action_type": "PCT",
      "value": -8.0,
      "auto_var_opex_link": false,
      "note": "RF-06 Q4/12월 예산 털기성 마케팅비 8% 감축"
    }
  ]
}
```

#### Response JSON (Python `Decimal` 100% 결정론적 산출 — 원안 vs 조정안 vs 전사 목표)
```json
{
  "scenario_name": "2027_경영계획_1차챌린지_조정안",
  "company_summary_100m": {
    "revenue":          {"original_plan": 4200.0, "simulated_plan": 4380.0, "delta": 180.0,  "delta_pct": 4.3},
    "opex":             {"original_plan": 3780.0, "simulated_plan": 3767.0, "delta": -13.0,  "delta_pct": -0.3},
    "operating_profit": {"original_plan": 420.0,  "simulated_plan": 613.0,  "delta": 193.0,  "delta_pct": 46.0},
    "opm_pct":          {"original_plan": 10.0,   "simulated_plan": 14.0,   "delta_pp": 4.0},
    "vs_ceo_target_op": {"ceo_target": 600.0, "original_gap": -180.0, "simulated_gap": 13.0, "target_achieved": true}
  },
  "division_impacts": [
    {
      "division_id": "DIV_ENTERPRISE",
      "rev_delta": 180.0,
      "opex_delta": 27.0,
      "op_delta": 153.0,
      "resolved_flags": ["RF-01_REVENUE_SANDBAGGING"]
    },
    {
      "division_id": "DIV_MEDIA",
      "rev_delta": 0.0,
      "opex_delta": -40.0,
      "op_delta": 40.0,
      "resolved_flags": ["RF-06_DEC_BUDGET_FLUSH"]
    }
  ],
  "monthly_op_series": {
    "original":  [28.0, 29.0, 31.0, 32.0, 33.0, 34.0, 35.0, 36.0, 37.0, 38.0, 39.0, 48.0],
    "simulated": [41.0, 42.0, 44.0, 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 64.0, 65.0, 72.0]
  }
}
```

### 3.3 1화면 데모 UI 와이어프레임 (Streamlit / React 1일 구현용)

```text
+---------------------------------------------------------------------------------------------------+
| [Header] 2027 경영계획 검증 & What-if 시뮬레이터    | 전사 목표 OP: 600억 | 현재 갭: +13억 (달성!) |
+---------------------------------------------------------------------------------------------------+
| [좌측: 챌린지 & 조정 패널 (35%)]               | [우측: 실시간 영향 대시보드 (65%)]                  |
|                                                |                                                   |
| 1. 부서 선택: [ 엔터프라이즈사업부 v ]         | +--------------+ +--------------+ +-------------+ |
|    탐지 Red Flags:                             | | 매출 (조정)  | | OpEx (조정)  | | 영업이익    | |
|    🔴 RF-01 매출 샌드배깅 (-7.2% vs BAU)       | | 4,380억      | | 3,767억      | | 613억 (+193)| |
|    🟡 RF-03 Q4 하키스틱 (+4.8%p)               | | (+180억↑)    | | (-13억↓)     | | OPM 14.0%   | |
|                                                | +--------------+ +--------------+ +-------------+ |
| 2. 원클릭 보정 (Quick Snap):                   |                                                   |
|    [⚡ BAU 추세선 맞추기] [⚡ 하키스틱 평탄화] | [차트: 월별 매출·OpEx 추이 (과거12M + 원안 + 조정)]|
|                                                |   점선: BAU Baseline & 80% 밴드(음영)              |
| 3. 수동 미세 조정 (Plan Only):                 |   회색선: 사업부 원안  |  파란실선: What-if 조정안 |
|    적용 기간: [연간] [H1] [H2] [Q4] [특정월]   |                                                   |
|    매출 조정(%): [------|====] +4.3%           | [표: 부서별 갭 변화 & 챌린지 질의서 초안]         |
|    OpEx 조정(%): [====|------] -8.0%           |  - 엔터프라이즈: OP +153억 | [📋 챌린지 질문 복사]|
|    [v] 매출 연동 변동비 자동 반영 (15%)        |  - 미디어사업부: OP  +40억 | [📋 챌린지 질문 복사]|
|                                                |                                                   |
| [+ 조정안 스택에 추가]   [시나리오 확정 저장]  | [하단 탭: 추출된 Key Factors (Fact vs Assumption)]|
+---------------------------------------------------------------------------------------------------+
```

> [!TIP]
> **데모 시연의 황금 동선 (3분 임팩트 시나리오)**:
> 1. 사업부 원안 업로드 → 전사 영업이익 `420억`(목표 600억 대비 **`-180억` 미달**) 및 빨간 배지(`RF-01 샌드배깅`, `RF-06 12월 예산 털기`) 즉시 점등.
> 2. **Fact vs Assumption 탭**에서 *"엔터프라이즈 사업부가 확정 Fact 없이 '보수적 시장 가정'만으로 매출을 낮춤"*을 확인하고, **[📋 챌린지 질문 복사]** 시연.
> 3. 좌측에서 **[⚡ BAU 추세선 맞추기]** + **Q4 마케팅비 `-8%`** 슬라이더 조작 → 0.1초 만에 전사 영업이익이 **`613억`(목표 `+13억` 초과 달성)**으로 반전되는 차트·KPI 변화 확인 → **[시나리오 확정 저장]**으로 연도 중 Do/See 모듈의 `KeyFactor`로 등록!
