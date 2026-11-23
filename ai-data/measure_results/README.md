# 측정 결과 (지표 유형별)

BE 결과를 정답표와 비교한 측정 결과 요약을 지표 유형별로 모읍니다.

| 폴더 | 지표 |
| --- | --- |
| `read_conversion/` | 인식률, 판독 정확도, 음수·빈칸→0·단위 변환 정확도 |
| `gap/` | 갭 재현율(탐지율), 대조군 오탐률 |
| `boundary/` | 임계 경계 사례(G01) |
| `error_detection/` | 오류 의심 탐지, 파일 단위 차단 적용 여부(E01) |

## 규칙 (D-22·D-08 확정, 2026-11-20)

- 파일 이름: `날짜_회차_세트.json` (예: `20261118_1차_S02연간60.json`). 실측이 아닌 참고값은 `참고예상치`를 이름에 넣고 `run.kind`를 `reference_estimate`로 한다.
- 내용: 요약 수치만. 현업 코드 형태의 값(팀코드·예산코드 등)과 줄 키가 든 덤프·CSV는 이 폴더에 두지 않는다. 덤프는 저장소 밖(`synthetic-data/measure_*`)에서 팀 안 직접 전달만 한다.
- **JSON 스키마 임의 변경 금지:** BE가 이 폴더의 JSON을 직접 읽어 `GET /validation-results`(검증 결과 화면 UI-08)로 제공하므로, `run.round`, `metric_name`, `template_key`, `status`, `note` 등 약속된 키 이름·구조를 임의로 바꾸거나 삭제하지 않는다.
- **`template_key` 규칙:** 합성 측정으로 운영 DB `template_id`가 `null`일 때 화면 양식 이름을 표시하기 위해 각 metric에 BE 기준 양식 키(`"ATTACHMENT_1"`, `"ATTACHMENT_2"`, `"ATTACHMENT_3"`)를 함께 기록한다(`dev_seed.sql`·`attachment1~3.json`과 동일).
- `mlflow_run_id`는 null이다(MVP 기간, PM 11/17 결정).
- `status`: `measured`(측정), `no_case`(해당 사례 없음), `unmeasured`(미측정), `reference`(참고값).
- **공식 인식률 평가에서 `S01` 제외:** `S01`은 매출 35줄 중 5줄만 사용한 초기 시연 샘플이므로 공식 인식률 평가 대상에서 제외한다(인식률에 한함).
- **새 회차 JSON 반영 체크리스트:** 새 회차 결과 JSON을 커밋·병합하면 BE에 **재빌드·재배포**를 요청해야 운영 검증 결과 화면(UI-08)에 반영된다.

## 지표 구분 (API 노출 4개 vs 내부 검증 6개)

| 구분 | 지표 (`metric_name`) | 용도 |
| --- | --- | --- |
| **API·화면 노출 (4개)** | `recognition_rate`, `read_accuracy`, `unit_conversion_accuracy`, `negative_conversion_accuracy` | `GET /validation-results` → UI-08 검증 결과 화면 표시 (`read_conversion/*.json`) |
| **내부 검증·보고 (6개)** | `blank_to_zero_accuracy`, `gap_recall`, `gap_false_positive_rate`, `boundary_match`, `error_detection_rate`, `file_block_applied` | API 미노출. 2차 실측·발표·결함 보고용으로 이 폴더에 동일하게 측정·보관 |

- 측정 방법: BE 적재 서비스·갭 엔진을 로컬에서 실행한 뒤 `evaluate_parser.py`로 채점했다. 인증·API 경로는 거치지 않았다.
