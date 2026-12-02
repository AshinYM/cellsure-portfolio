# 측정 결과 (지표 유형별)

BE 결과를 정답표와 비교한 측정 결과 요약을 지표 유형별로 모읍니다.

| 폴더 | 지표 |
| --- | --- |
| `read_conversion/` | 인식률, 판독 정확도, 음수·빈칸→0·단위 변환 정확도 |
| `gap/` | 갭 재현율(탐지율), 대조군 오탐률 |
| `boundary/` | 임계 경계 사례(G01) |
| `error_detection/` | 오류 의심 탐지, 파일 단위 차단 적용 여부(E01·E02) |

## 규칙 (D-22·D-08 확정, 2026-11-20)

- 파일 이름: `날짜_회차_세트.json` (예: `20261118_1차_S02연간60.json`). 실측이 아닌 참고값은 `참고예상치`를 이름에 넣고 `run.kind`를 `reference_estimate`로 한다.
- 내용: 요약 수치만. 현업 코드 형태의 값(팀코드·예산코드 등)과 줄 키가 든 덤프·CSV는 이 폴더에 두지 않는다. 덤프는 저장소 밖(`synthetic-data/measure_*`)에서 팀 안 직접 전달만 한다.
- **JSON 스키마 임의 변경 금지:** BE가 이 폴더의 JSON을 직접 읽어 `GET /validation-results`(검증 결과 화면 UI-08)로 제공하므로, `run.round`, `metric_name`, `template_key`, `status`, `note` 등 약속된 키 이름·구조를 임의로 바꾸거나 삭제하지 않는다. 2차 결과 JSON부터 `run.parser_version`(예: `"workbook-parser/2"`)을 파서 버전 구분용 허용 메타 키로 추가 기록했다(`ValidationResultService` 읽기 호환 확인).
- **`template_key` 규칙:** 합성 측정으로 운영 DB `template_id`가 `null`일 때 화면 양식 이름을 표시하기 위해 각 metric에 BE 기준 양식 키(`"ATTACHMENT_1"`, `"ATTACHMENT_2"`, `"ATTACHMENT_3"`)를 함께 기록한다(`dev_seed.sql`·`attachment1~3.json`과 동일).
- `mlflow_run_id`는 null이다(MVP 기간, PM 11/17 결정).
- `status`: `measured`(측정), `no_case`(해당 사례 없음), `unmeasured`(미측정), `reference`(참고값).
- **공식 인식률 평가에서 `S01` 제외:** `S01`은 매출 35줄 중 5줄만 사용한 초기 시연 샘플이므로 공식 인식률 평가 대상에서 제외한다(인식률에 한함).
- **새 회차 JSON 반영 체크리스트:** `G01`·`E01`·`E02` JSON은 BE `SCREEN_METRICS` 4종 밖이라 UI-08에 표시되지 않는다. 새 회차 JSON 커밋·병합 뒤 BE에 **재빌드·재배포**를 요청하는 이유는 `S02` `recognition_rate`의 `unmeasured` → `measured` 전환 등 `SCREEN_METRICS` 4종 갱신을 운영 UI-08에 반영하기 위해서다.

## 지표 구분 (API 노출 4개 vs 내부 검증 6개)

| 구분 | 지표 (`metric_name`) | 용도 |
| --- | --- | --- |
| **API·화면 노출 (4개)** | `recognition_rate`, `read_accuracy`, `unit_conversion_accuracy`, `negative_conversion_accuracy` | `GET /validation-results` → UI-08 검증 결과 화면 표시 (`read_conversion/*.json`) |
| **내부 검증·보고 (6개)** | `blank_to_zero_accuracy`, `gap_recall`, `gap_false_positive_rate`, `boundary_match`, `error_detection_rate`, `file_block_applied` | API 미노출. 2차 실측·발표·결함 보고용으로 이 폴더에 동일하게 측정·보관 |

## 측정 방법 및 2차 재현 절차

- 로컬 실행 기준(AI/Data 로컬 실측, 인증·API 경로 미경유; BE 재현·공식 확정은 별도):
  1. 대상 BE 커밋(2차 기준 `origin/main`의 BE `a3adb84`, `workbook-parser/2`)을 저장소 밖 임시 폴더로 추출하고 로컬 PostgreSQL 17.11을 기동한다.
  2. 합성 세트(`S02_연간60`, `G01_경계1`, `E01_오류3`, `E02_차단7`)를 실제 업로드와 같은 순서(`WorkbookLoadService.prepare` → `store`, `GapEngine.compare`, `ConfirmedValueCheck.compare`)로 실행해 셀·갭·`parse_runs`·`UPLOAD_BLOCKED details[]`·`parse_issues` 덤프를 추출한다. 덤프는 저장소 밖 임시 폴더에만 두고(합성 사업부코드·줄 키 포함), 하네스 스크립트는 저장소에 두지 않는다(요청 시 팀 내 직접 전달).
  3. `evaluate_parser.evaluate`(판독·인식률·변환·갭) 및 `evaluate_parser.evaluate_error_set`(차단·오류 위치 및 경고 유형 4-튜플 대조)로 채점하고 요약 수치만 이 폴더에 JSON으로 기록한다.
  4. `E02_차단7`은 BE 내장 `Attachment1ErrorSetTest`로도 7종 차단/비차단 및 경고 유형 일치를 교차 확인했다.
