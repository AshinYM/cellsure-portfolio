# `mock_data/p3_plan_review_dev/` — P3 계획 적정성 검증(`plan_review`) 합성 개발셋

## 1. 목적
- `4.16.3`(`CELL-192`) P3 `plan_review`의 Baseline → Red Flags(RF-01~10) → What-if를 하나의 흐름으로 100% 오프라인(`env -u OPENAI_API_KEY`, LLM 호출 0회) 검증하고 데모 입력으로 쓰기 위한 합성 데이터입니다.
- 실제 현업 수치·조직·계정이 아닌 **가상 값**입니다. 결과 객체는 `is_synthetic_data=True`와 합성 안내문을 함께 반환합니다.
- 개발셋(구현자 제작·열람)이며 확인 세트(holdout)가 아닙니다.

## 2. 파일 구성
| 파일 | 내용 |
|---|---|
| `departments.json` | 가상 부서 2곳(`DIV_ALPHA`·`DIV_BETA`) × 계정 5개. 계정마다 24개월 이력(`2024-01`~`2025-12`, 천원 정수)과 2026년 1~12월 계획, `is_variable_cost`·`prior_year_one_off_amount`, 부서별 `basis_types`(04 §2.1 `BasisType` 7종, RF-10 lite 입력) |
| `scenarios.json` | `plan_year`, 부서별 원안 RF 기대값(`expect_initial_flags`), What-if 시나리오 6종(조정 목록·목표 RF·기대 영업이익·부서별 해소/신규 RF) |

## 3. 생성 방법 (결정적, 난수 미사용)
- 이력: `기준값 × (1 + 월 성장률)^t × 월별 계절 계수 × (1 + ((t×7) mod 11 − 5) × 0.004)` 를 반올림한 천원 정수. 계절 계수 = `0.96, 0.94, 1.00, 0.98, 1.00, 1.02, 0.99, 0.98, 1.01, 1.02, 1.03, 1.07`.
- `DIV_ALPHA` (`basis_types`: `["가정_수요물량", "가정_비용집행"]` → 확정 사실 0건, 부서 단위 RF-10 AMBER 발동)
  - `REV_ALPHA_SUB`(매출, 기준 1,000,000·월 0.8%): 계획 = 전년 1~9월 × 0.86, 10~12월 × 1.02 → 샌드배깅(RF-01)·하키스틱(RF-03)·1월 절벽(RF-07)
  - `OPEX_ALPHA_MKT`(변동비, 매출 이력 × 10%): 계획 = 전년 × 1.06 → 매출-변동비 비동조(RF-09)·비용 패딩 YoY(RF-02), 원안 부수 RF: 캘린더 미반영(RF-05)
  - `OPEX_ALPHA_IDC`(고정비, 기준 300,000·월 0.2%): 계획 = 전년 월평균(+0~2 천원), 12월만 × 1.35 → 12월 털기(RF-06), 원안 부수 RF: 비용 패딩(RF-02)
- `DIV_BETA` (`basis_types`: `["확정사실_계약수주", "가정_비용집행"]` → 확정 사실 1건 포함, RF-10 정상 미발동)
  - `REV_BETA_SVC`(매출, 기준 600,000·월 0.4%): 계획 = PR 1 `validate_plan_baseline` 기준선, 1월만 직전 10~12월 평균 × 0.80 → 1월 절벽(RF-07), 원안 부수 RF: 캘린더 미반영(RF-05)
  - `OPEX_BETA_CONS`(고정비, 기준 150,000): 전년 7월에 일회성 120,000 가산, `prior_year_one_off_amount=120000`, 계획 = 전년 그대로 → 일회성 미제거(RF-04)
- 기대값(`expect_*`)은 위 입력으로 현재 구현을 실행해 고정했으며, `target_flags`(시나리오가 해소하려는 RF)는 사람이 정한 의도로 기대값과 별도로 검사합니다.

## 4. 시나리오 (6종)
| 시나리오 | 조정 | 목표 RF |
|---|---|---|
| `P3-WI-01` | `DIV_ALPHA` 매출 `SNAP_BAU` + 변동비 연동 | RF-01 |
| `P3-WI-02` | `DIV_ALPHA` 매출 `SMOOTH_HOCKEY_STICK` | RF-03 |
| `P3-WI-03` | `OPEX_ALPHA_IDC` 12월 `PCT -12` | RF-06 |
| `P3-WI-04` | `OPEX_BETA_CONS` `STRIP_ONEOFF` | RF-04 |
| `P3-WI-05` | `REV_BETA_SVC` 1월만 `SNAP_BAU` | RF-07 |
| `P3-WI-06` | 01·03·04·05 순차 적용(1차 챌린지 조정안) | RF-01·04·06·07 |

- 참고: 매출을 BAU로 스냅하거나 평탄화하면 월별 비중이 전년과 같아져 2026년 명절·영업일 이동 월에서 RF-05(캘린더 미반영)가 새로 생깁니다(`introduced`). 원안 `REV_BETA_SVC`(계획=기준선)에서도 같은 이유로 RF-05가 켜지며 이는 Baseline에 캘린더 항이 없는 구조적 한계입니다(**2차 백로그: `SNAP_BAU` 캘린더 보정**). 조정안도 캘린더 리페이싱이 필요하다는 데모 포인트로 둡니다.
- `STRIP_ONEOFF` 누적 주의: What-if 조정은 입력 순서대로 누적 적용되므로, 같은 계정에 `STRIP_ONEOFF`를 두 번 넣으면 전년 일회성 금액이 두 번 차감됩니다(건너뛰기 없음, 계정당 1회 호출 권장).
- `prior_year_one_off_amount`·`is_variable_cost`는 운영에서는 호출부(BE/파이프라인)가 소명 DB·계정 마스터에서 주입하는 값이며, 이 개발셋에서는 가상으로 채웠습니다.

## 5. 실행
```bash
cd ai-data/analysis
env -u OPENAI_API_KEY ../../.venv/bin/pytest tests/plan_review/test_plan_review_dev_set.py -q
```

제작: AI/Data2(담당 A), 2026-12-01
