# P3 계획 근거 유형 확인 세트 (`mock_data/p3_basis_eval_holdout/`)

> **구현자 미열람 원칙 (`AGENTS.md` 4장 4번):** 본 세트는 담당 B(`AI/Data3`)가 제작한 **구현자 미열람 교차 확인 세트**입니다.
> `plan_review/basis_classifier.py` 구현자인 담당 A(`AI/Data2`)는 `cases.json`·`expected.json` 내용을 열지 않고 `MANIFEST.sha256` 해시와 이 README의 형식·채점 기준만 확인합니다.

- **대상:** `4.16.3`(`CELL-192`) P3 `classify_plan_bases` — 자연어 계획 근거 문장 1개 → `BasisType` 7종 중 1개
- **제작:** 담당 B (100% 신규 가상 합성 문장, 현업 원본·회사명·실명 없음)
- **실행:** 담당 B (구현자가 아닌 제작자, 사전 해시 고정 후 **1회만 실행, 실행 후 소진**, 12/1 A·B 합의)
- **구성:** `cases.json` 24건, `expected.json` 24건(정답표), `MANIFEST.sha256`

## 1. 무결성 검증

```bash
cd ai-data/analysis/mock_data/p3_basis_eval_holdout
shasum -a 256 -c MANIFEST.sha256
```

해시는 `tests/test_eval_set_p3_basis_holdout.py`의 상수로도 고정되어 있습니다(MANIFEST만 다시 만드는 실수 차단).

## 2. 파일별 필드 (내용 미열람 채점기 작성용)

### `cases.json` (배열, 24건)
| 필드 | 형식 | 설명 |
| :--- | :--- | :--- |
| `case_id` | `str` (`P3B-H01`~`P3B-H24`) | 케이스 고유 ID |
| `text` | `str` | 계획 근거 문장 1개 (`classify_plan_bases`의 `texts` 원소) |

### `expected.json` (배열, 24건 — `cases.json`과 1:1 순서 일치)
| 필드 | 형식 | 설명 |
| :--- | :--- | :--- |
| `case_id` | `str` | `cases.json`과 조인 키 |
| `expected_basis_type` | `str` | `BasisType` 멤버명 7종 중 1개 |
| `expected_is_fact` | `bool` | `expected_basis_type`이 `FACT_`로 시작하면 `true` |
| `category` | `str` | 케이스 유형(`clear`·`negation`·`fact_without_rule_keyword`·`subtype_by_definition`), 채점에 쓰지 않음 |

## 3. 판정 기준 (12/1 A·B 합의 — 해시 고정 전 명문화)

1. 입력 단위는 문장 1개, 출력은 라벨 1개입니다. "분류 불가" 값은 없습니다.
2. 라벨은 `docs/research/04` §2.1 `BasisType` 멤버명 7종입니다.
   - `FACT_CONTRACT`(기체결 계약·약정 물량), `FACT_FIXED_COST`(기집행 CAPEX 감가·확정 임단협/인력), `FACT_CALENDAR`(공휴일·선거·규제/요율 변경)
   - `ASSUMPTION_DEMAND`(미확정 수주·가입자 순증), `ASSUMPTION_PRICE`(판가 인상·할인율), `ASSUMPTION_COST`(미확정 채용·마케팅 예산·외주 공수), `ASSUMPTION_MACRO`(환율·경기·경쟁사 대응)
3. **FACT / ASSUMPTION 경계:** 체결·확정·고시 완료·기집행 = FACT, 예정·전망·목표·가정 = ASSUMPTION. "아직 확정되지 않았지만"처럼 확정 신호가 부정되면 ASSUMPTION입니다.
4. **세부 유형:** 문장이 기대는 전제를 기준으로 2번 정의를 따릅니다(예: 요율 변경은 비용 계정에 반영되어도 `FACT_CALENDAR`, 경쟁사 움직임은 매출에 반영되어도 `ASSUMPTION_MACRO`).

## 4. 채점과 합격 기준

- **주 지표:** FACT 이진 정확도(`expected_is_fact` 일치 비율). RF-10 lite 판정에 직접 쓰입니다.
- **보조 지표:** 7종 정확도(`expected_basis_type` 일치 비율).
- **참고 지표:** FACT 재현율(FACT 문장을 ASSUMPTION으로 본 건은 RF-10 오경보 방향), 라벨별 Precision/Recall.
- **합격 기준 (B 제안, 실행 전 A 동의로 확정):** FACT 이진 정확도 **≥ 0.9000** 그리고 7종 정확도 **≥ 0.8000** 그리고 `error_count == 0`(LLM 오류·응답 검증 실패로 라벨이 없는 건 0). 비율은 `Decimal` 소수 넷째 자리 `ROUND_HALF_UP`.
- 라벨 분포: FACT 10건(`FACT_CONTRACT` 4·`FACT_FIXED_COST` 3·`FACT_CALENDAR` 3), ASSUMPTION 14건(`ASSUMPTION_DEMAND` 4·`ASSUMPTION_COST` 4·`ASSUMPTION_PRICE` 3·`ASSUMPTION_MACRO` 3).

## 5. 실행 규율

- 분류 프롬프트·Few-shot의 SHA-256을 실행 전에 실행 기록에 남기고, 담당 B가 확인한 뒤 실행합니다.
- **사전 고정 값 (12/1 담당 A 공유):** `basis_prompt_sha256()` = `e7dcf35bbd90567e4288c8711287f6fe7b87f23695ddb1af4c6fdfe0d274c76e`
  (대상: `SYSTEM_PROMPT` + `FEW_SHOT_BLOCK` 9종 + `USER_PROMPT_TEMPLATE`, 모델 기본값 `gpt-4o-mini`). 실행 직전 `basis_classifier.py`에서 같은 값으로 재계산되는지 대조하고, 다르면 실행하지 않습니다.
- 확인 세트 문장을 프롬프트·Few-shot·개발 테스트에 쓰지 않습니다.
- **호출 방식:** 케이스 1건마다 `classify_plan_bases([text], llm_client)`를 1회 호출합니다(24건 = 24회, 한 배치로 묶지 않음). 반환 `BasisType`의 멤버명(`.name`)을 `expected_basis_type`과 비교하고, 반환이 `()`인 건은 그 케이스만 `error_count`에 더합니다.
- 1회만 실행합니다. 결과를 본 뒤 프롬프트를 고쳐 다시 돌리면 별도 실행(비블라인드 사후 검증)으로 구분합니다.

## 6. 결과 기록 시 함께 적을 한계

1. 24건은 작은 표본입니다.
2. `P3B-H10`은 12/1 합의 메시지의 규칙 예시를 변형한 케이스라 실제 일반화 성능보다 쉽게 맞을 수 있습니다.
3. `subtype_by_definition` 3건은 세부 유형 경계 케이스입니다(FACT 이진 판정은 경계가 아님).

제작: AI/Data3(담당 B), 2026-12-01
