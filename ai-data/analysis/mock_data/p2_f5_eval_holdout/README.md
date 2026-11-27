# P2 F5 확인 세트 (`mock_data/p2_f5_eval_holdout/`)

- **제작:** 담당 B (100% 합성 데이터, 현업 원본 수치·회사명·실명 없음, 공개 `03` §4 골든 표와 비중복 신규 시나리오)
- **실행:** 담당 A (사전 해시 고정 후 **1회만 실행 — 실행 후 소진**, `AGENTS.md` 4장 4번)
- **구성:** `cases.json` (18건), `expected.json` (18건 정답표), `MANIFEST.sha256`

## 무결성 검증 방법
```bash
cd ai-data/analysis/mock_data/p2_f5_eval_holdout
shasum -a 256 -c MANIFEST.sha256
```

## 파일별 필드 스키마 (내용 미열람 채점기 작성용)

### `cases.json` (배열, 18건)
| 필드 | 형식 | 설명 |
| :--- | :--- | :--- |
| `case_id` | `str` (`F5-H01`~`F5-H18`) | 케이스 고유 ID |
| `category` | `str` | 평가 유형 분류 코드 |
| `org_id` / `org_name` | `str` | 합성 조직 코드·명칭 |
| `account_code` / `account_name` | `str` | 합성 계정 코드·명칭 |
| `sheet_type` | `REVENUE` \| `OPEX` | 손익 시트 구분 |
| `year_month` | `YYYY-MM` | 대상 연월 |
| `target_gap_krw_thousand` | `int` (천원) | 대상 셀 갭 금액 |
| `text` | `str` | 입력 소명 원문 |

### `expected.json` (배열, 18건 — `cases.json`과 1:1 순서 일치)
| 필드 | 형식 | 채점 비교 기준 |
| :--- | :--- | :--- |
| `case_id` | `str` | `cases.json`과 1:1 조인 키 |
| `status` | `ReconciliationStatus` (5종) | **정확 일치 필수** |
| `explained_sum` | `int` (천원) | **정확 일치 필수** (`is_range_match=True`이면 `target_gap`) |
| `unexplained_gap` | `int` (천원) | **정확 일치 필수** (`target_gap - explained_sum`) |
| `is_range_match` | `bool` | **정확 일치 필수** |
| `has_approximate_item` | `bool` | **정확 일치 필수** |
| `explained_min_krw_thousand` | `int \| null` | **정확 일치 필수** (범위 항목 포함 시 정수, 아니면 `null`) |
| `explained_max_krw_thousand` | `int \| null` | **정확 일치 필수** (범위 항목 포함 시 정수, 아니면 `null`) |
| `expected_leaf_count` | `int` | 참고(추출된 leaf 항목 수) |
| `expected_subtotal_count` | `int` | 참고(제외된 상위 소계 항목 수) |
| `expected_unit_rejection_count` | `int` | **정확 일치 필수** (`len(summary.unit_check_rejections)`, 정산 단계 거절 사유만: 단위 미상·비정수 천원 등) |
| `expected_percent_reference_count` | `int` | **정확 일치 필수** (`len(summary.percent_reference_items)`) |
| `expect_sign_direction_conflict` | `bool` | **정확 일치 필수** (`labeling.py`가 정산 전에 부호-방향 충돌로 차단했는지. `unit_check_rejections`에는 세지 않음) |
| `expect_llm_calls_zero` | `bool` | `true`인 케이스는 **LLM 호출 0회 필수** |

## 운영·보완 장치 (`AGENTS.md` 4장 4번)
1. 담당 A는 F5 구현 완료 전 `cases.json`·`expected.json` 내용을 열지 않고 `MANIFEST.sha256` 해시만 확인한다.
2. 확인 세트는 **1회 실행 후 소진**한다. 결과를 본 뒤 코드를 고쳐 재실행하면 별도 실행으로 구분한다.
3. 담당 B는 해시 고정 후 본 확인 세트를 수정하지 않으며, 확인 세트 문장을 `reconcile/labeling.py` 프롬프트·Few-shot에 사용하지 않는다.
4. 담당 B는 `labeling.py` 프롬프트·Few-shot의 SHA-256을 실행 기록에 먼저 남긴 뒤 담당 A에게 1회 실행을 요청한다.
5. 실행 결과 기록에 **"확인 세트 제작자와 라벨링 구현자가 같음"**을 한계로 명시한다.
