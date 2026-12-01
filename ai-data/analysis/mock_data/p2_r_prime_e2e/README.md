# `mock_data/p2_r_prime_e2e/` — P2 R' × 4.6.6 QnA 종단(E2E) 통합 시나리오 데이터셋

## 1. 목적 및 비겹침 원칙
- **목적:** `4.6.6`(`CELL-191`) QnA 도구(`qna/tools.py`)·오케스트레이터(`qna/orchestrator.py`)·사후 검증기(`qna/verifier.py`)와 P2(`CELL-207`) 실제 리포트 R' 빌더(`report_r_prime_builder.py` → `reconcile` + `audit`)의 종단(E2E) 연동을 100% 오프라인(`env -u OPENAI_API_KEY`)으로 검증하고, 12/2~3 통합 테스트에 재사용하기 위한 합성 시나리오 묶음입니다.
- **비겹침 보장:**
  - 100% 신규 가상 조직(`ORG_CLOUD`·`ORG_COMMERCE`·`ORG_SECURITY`), 신규 계정(`REV_SUB`·`OPEX_IDC`·`OPEX_MKT`·`OPEX_CONS`), 신규 합성 문장만 사용합니다.
  - 기존 평가·확인 코퍼스(`explanations.json`, `history_13m/`, `p1_eval*`, `p2_f5_eval/`, `p2_f6_eval*`, `p2_defect_eval_holdout/`, `docs/research/03_p2_reconciliation_rag_audit.md`)와 소명 문장 중복 **0건**을 `tests/qna/test_qna_r_prime_e2e.py`에서 자동 검증합니다.
  - 구현자 미열람 확인 세트(담당 B 제작 F5 확인 세트)는 열람·참조하지 않습니다.
- **참고 고지 (`FR-M6-14`):** 모든 R' 판별 결과는 검토 참고용이며 승인·반려를 자동 결정하지 않습니다.

## 2. 파일 구성
| 파일 | 내용 |
|---|---|
| `monthly_pnl.json` | 3개 조직 × 8개 셀 × 7개월(`2026-04` ~ `2026-10`, 총 56행), 천원 `StrictInt` 및 `Decimal` `gap_rate` 정합 |
| `explanations.json` | 당월(`2026-10`) 검증 대상 9건(`E2E-DOC-01`~`09`, 총 17건) + 과거 이력(`2026-05`~`2026-09`) 8건(`E2E-HIST-01`~`08`) |
| `scenarios.json` | 9종 E2E 시나리오 입력·권한 컨텍스트·Mock 라벨링 응답·기대 상태/경고/결함/라벨 명세 |

## 3. 시나리오 카탈로그 (9종)
| 시나리오 | 대상 문서 | 승인 상태 | 검증 핵심 (F5 × F6 × QnA 경계) |
|---|---|---|---|
| `E2E-01` | `E2E-DOC-01` | `APPROVED` | F5 `UNDER_EXPLAINED` + Chroma 임베딩 보충 `CHRONIC_ONE_OFF` → `구조적_경상` 재분류 + 오케스트레이터 동일 `doc_id` 병합 · Half-ULP 풀 체인 |
| `E2E-02` | `E2E-DOC-02` | `APPROVED` | F5 범위 일치(`MATCHED`, `약 11~13억`) + 인접 2개월 이연 `ZOMBIE_TIMING` → `구조적_경상` 재분류 |
| `E2E-03` | `E2E-DOC-03` | `APPROVED` | F5 단일값 `MATCHED` + `PHANTOM_REVERSAL` 단독 불변식(재분류 없음·근거 빈 목록·`MISSING_RECOVERY_MONTH` 면제) |
| `E2E-04` | `E2E-DOC-04` | `UNAPPROVED` | 미승인 차단(`include_unapproved=False`) vs 허용(`[미승인]` 라벨 강제·재시도) + F5 `OVER_EXPLAINED` + 과거 비승인 이력 제외(`CHRONIC` 미발동) |
| `E2E-05` | `E2E-DOC-05` | `REJECTED` | 반려 열람(`[반려]` 라벨) + 금액 미기재 `NO_AMOUNT_MENTIONED` (라벨링 호출 0회, 결함 판정 1회) |
| `E2E-06` | `E2E-DOC-06` | `APPROVED` | F5 `SIGN_MISMATCH` + 직전월 반대 부호 정상 역분개(`PHANTOM_REVERSAL` 미발동) |
| `E2E-07` | `E2E-DOC-07` | `APPROVED` | F5 명시 부호-방향 충돌(`SIGN_DIRECTION_CONFLICT` → `NO_AMOUNT_MENTIONED`) + 메모리 전용 `CHRONIC_ONE_OFF` 판단불가 완화 + `PHANTOM_REVERSAL` 동시 보존 |
| `E2E-08` | `E2E-DOC-08` | `APPROVED` | 타 조직(`ORG_SECURITY`) 권한 위반 → `PERMISSION_DENIED` (R' 빌더·LLM 호출 0회) |
| `E2E-09` | `E2E-DOC-09` | `APPROVED` | 회수월 누락 선집행 이연(`#선집행이연`, 역분개 면제 비대상) → `MATCHED` + `MISSING_RECOVERY_MONTH` · `[이연 시점]` 보완 질문 발동 (`E2E-03` 면제 대비, 동일 셀 `doc_id` 분리 조회) |

## 4. 오프라인 실행 방법
- *(오프라인 단위 벡터 참고)* `tests/qna/test_qna_r_prime_e2e.py`의 `E2E-01` Chroma 테스트는 단위 벡터(`[1.0, 0.0, 0.0]`)를 사용하므로 코사인 유사도가 항상 `1.0`으로 고정됩니다(12/2~3 실 임베딩 검증 시 실제 임베딩 모델 벡터로 대체).
```bash
cd ai-data/analysis
env -u OPENAI_API_KEY ../../.venv/bin/pytest tests/qna/test_qna_r_prime_e2e.py -q
```
