# P2 F6 확인 세트 (`mock_data/p2_f6_eval_holdout/`)

- **제작:** 담당 A (100% 합성 데이터, 현업 원본 수치·회사명·실명 없음, `history_13m` 및 `03` §4 골든 표와 비중복 신규 조직·계정·시나리오)
- **실행:** 담당 B (사전 해시 고정 후 **1회만 실행 — 실행 후 소진**, `AGENTS.md` 4장 4번)
- **구성:** `monthly_pnl.json` (63행), `history_explanations.json` (29건), `cases.json` (20건), `expected.json` (20건 정답표), `MANIFEST.sha256`

## 무결성 검증 방법
```bash
cd ai-data/analysis/mock_data/p2_f6_eval_holdout
shasum -a 256 -c MANIFEST.sha256
```
또는 Python에서 `eval_p1_models.verify_eval_dir_hashes(eval_dir, manifest, required_files=("monthly_pnl.json", "history_explanations.json", "cases.json", "expected.json"))`로 검증합니다.

## 파일별 필드 스키마 (내용 미열람 채점기 작성용)

### `monthly_pnl.json` (배열, 63행 — `contracts.MonthlyPnl` 스키마)
- 20개 케이스의 당월(`2026-10`) 및 과거 월(`t-7`~`t-1`) 월별 손익 행.
- `PHANTOM_REVERSAL` 판정은 소명 컬렉션이 아니라 본 `MonthlyPnl`을 기준으로 수행합니다.

### `history_explanations.json` (배열, 29건 — `contracts.ExplanationDoc` 스키마)
- 과거 월(`2026-03`~`2026-09`) 소명 이력.
- `approval_status`에 `APPROVED` 외 `UNAPPROVED`·`REJECTED` 문서가 섞여 있으므로, F6 기본 감사 조회는 `vector_store.py` 기본 승인본 필터(`APPROVED` 전용)를 통과해야 합니다.

### `cases.json` (배열, 20건)
| 필드 | 형식 | 설명 |
| :--- | :--- | :--- |
| `case_id` | `str` (`F6-H01`~`F6-H20`) | 케이스 고유 ID |
| `category` | `str` | 평가 유형 분류 코드 |
| `doc_id` | `str` (`F6H_...`) | 당월 소명 고유 ID |
| `org_id` / `org_name` | `str` (`ORG_H_...`) | 합성 조직 코드·명칭 (20개 케이스 모두 고유 `(org_id, account_code)` 셀) |
| `account_code` / `account_name` | `str` | 합성 계정 코드·명칭 |
| `sheet_type` | `REVENUE` \| `OPEX` | 손익 시트 구분 |
| `year_month` | `YYYY-MM` | 대상 연월 (`2026-10`) |
| `gap_amount` | `int` (천원) | 대상 셀 갭 금액 (`monthly_pnl.json`과 일치) |
| `claimed_impact_nature` | `ImpactNature` (4종) | 소명 주장 지속성 (`구조적_경상` \| `시점차_이연` \| `일회성` \| `판단불가`) |
| `primary_tag` | `ReasonTag` | 당월 표준 사유 태그 |
| `text` | `str` | 당월 소명 원문 |
| `tags` | `list[str]` | 원본 `#` 태그 목록 |

### `expected.json` (배열, 20건 — `cases.json`과 1:1 순서 일치)
| 필드 | 형식 | 채점 비교 기준 |
| :--- | :--- | :--- |
| `case_id` | `str` | `cases.json`과 1:1 조인 키 |
| `expected_alerts` | `list[str]` | 정렬된 경고 코드 목록(`CHRONIC_ONE_OFF`, `ZOMBIE_TIMING`, `PHANTOM_REVERSAL`), **정확 일치 필수** |
| `expected_audited_nature` | `ImpactNature` (4종) | 감사 후 지속성 (`CHRONIC_ONE_OFF`·`ZOMBIE_TIMING` 발동 시 `구조적_경상` 재분류), **정확 일치 필수** |
| `expect_reclassified_to_structural` | `bool` | 구조적(`구조적_경상`) 재분류 여부, **정확 일치 필수** |
| `expected_reversal_gate_decision` | `ReversalGateDecision` (5종) | `gates.evaluate_reversal_gate(text).decision` 결과, **정확 일치 필수** |
| `expect_exempt_missing_recovery_month` | `bool` | `PRIOR_MONTH_ACCRUAL_TRUEUP`에 따른 `MISSING_RECOVERY_MONTH` 면제 여부, **정확 일치 필수** |
| `expect_mixed_accounting_review` | `bool` | `CONFLICT_MIXED_ACCOUNTING_REVIEW` 혼재 검토 라우팅 여부, **정확 일치 필수** |
| `expected_matched_history_doc_ids` | `list[str]` | 보조 지표(일치율 기록용, 합격 기준 아님) |
| `notes` | `str` | 사후 오류 분석용 메모 |

## 채점 규약 (`AGENTS.md` 4장 3번 "F6 감사 경계 규칙" 정합)
1. **이력 소명의 지속성 기준:** 정답표는 `history_explanations.json`의 `metadata.tags`로 확정했다. `#일회성` = 일회성, `#매출이연`·`#집행이연`·`#선집행이연` = 시점차 이연, `#이연회수` = 이연 회수. 구현이 태그가 아니라 본문 분류를 써도 되지만 정답표는 이 기준이다.
2. **창 규칙:** 당월(`t`)은 제외하고 직전 N개월만 센다. `CHRONIC_ONE_OFF`는 `t-6~t-1`, `ZOMBIE_TIMING`은 `t-3~t-1`, `PHANTOM_REVERSAL`은 `t-2~t-1`이다. 승인 필터는 `APPROVED`만 센다. `CHRONIC_ONE_OFF`의 '유사한 원인' 판정 방식(유사도 등)은 구현 재량이며, 정답표는 같은 사건 유형이 반복되는 경우만 유사로 본다.
3. **연속·부호:** "연속"은 달력상 인접한 월을 뜻한다. "반대 부호"는 두 값의 곱이 0보다 작을 때(`prev_gap * curr_gap < 0`)이고, 0원은 반대 부호가 아니다. `ZOMBIE_TIMING`의 회수 이력은 같은 창(`t-3~t-1`)에 반대 부호이면서 `#이연회수` 태그를 가진 이력으로 본다.
4. **PHANTOM 판정:** `MonthlyPnl`로만 판정한다. 직전 2개월(`t-2~t-1`)에 당월과 반대 부호이면서 `abs(prev_gap) * 2 >= abs(curr_gap)`인 행이 있으면 정상 역분개(경고 없음), 아니면 발동한다. t-1 또는 t-2 중 어느 한 달이라도 조건을 만족하면 정상 역분개다. **과거 소명이 있든 없든 판정에 영향을 주지 않는다**(소명 유무는 PHANTOM 결과를 바꾸지 않는다). `MonthlyPnl` 행이 없으면 갭 0으로 본다. 단 PHANTOM은 소명 `text`가 `gates.evaluate_reversal_gate`에서 `PRIOR_MONTH_ACCRUAL_TRUEUP`으로 판정될 때만 평가한다. 다른 판정(`ONEOFF_EXCLUDED`·`NOT_APPLICABLE`·`CONFLICT_MIXED_ACCOUNTING_REVIEW` 등)에서는 `MonthlyPnl` 갭과 관계없이 발동하지 않는다. `PHANTOM_REVERSAL` 단독 발동은 감사 후 지속성(`expected_audited_nature`)을 재분류하지 않고 기존 소명 성격을 유지한다.
5. **셀 키:** `(org_id, account_code)` 쌍이다. 같은 `account_code`가 다른 조직에도 있으므로 `account_code`만으로 조회하면 안 된다.
6. **`expect_reclassified_to_structural`:** 소명 주장이 `구조적_경상`이 아니었는데 감사 후 `구조적_경상`으로 바뀐 경우만 `true`다(소명 주장이 이미 `구조적_경상`이면 `false`).
7. **`expected_matched_history_doc_ids`:** 합격 기준이 아니라 보조 지표다. 결과 리포트에 일치율만 기록한다. `CHRONIC_ONE_OFF`·`ZOMBIE_TIMING` 경고에만 채워지고 `PHANTOM_REVERSAL`은 항상 빈 목록(`[]`)이다.
8. **`expected_reversal_gate_decision` 계열:** 입력은 소명 `text` 하나이며, `gates.evaluate_reversal_gate(text)`의 판정(`decision`, `exempt_missing_recovery_month`, `requires_mixed_accounting_review`)과 같은 의미다.

## 시나리오 구성 요약 (총 20건)
| 구분 | 건수 |
| :--- | ---: |
| `CHRONIC_ONE_OFF` 발동 | 3 |
| `ZOMBIE_TIMING` 발동 | 3 |
| `PHANTOM_REVERSAL` 발동 | 3 |
| 경고 없음 (`expected_alerts == []`) | 11 |
| **합계** | **20** |

## 운영 원칙 (`AGENTS.md` 4장 4번)
1. 담당 B는 F6(`audit/`) 구현·사전 고정 완료 전 `cases.json`·`history_explanations.json`·`monthly_pnl.json`·`expected.json`과 테스트 파일(`tests/test_eval_set_p2_f6_holdout.py`) 내용을 열지 않고 `MANIFEST.sha256` 해시만 확인한다(**구현자 열람 금지**).
2. 확인 세트는 **사전 고정 후 1회 실행으로 소진**한다. 결과를 본 뒤 코드를 고쳐 재실행하면 별도 실행으로 구분한다.
3. 담당 A는 해시 고정 후 본 확인 세트를 수정하지 않는다.
