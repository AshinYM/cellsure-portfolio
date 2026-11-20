# 측정 결과 (지표 유형별)

BE 결과를 정답표와 비교한 측정 결과 요약을 지표 유형별로 모읍니다.

| 폴더 | 지표 |
| --- | --- |
| `read_conversion/` | 인식률, 판독 정확도, 음수·빈칸→0·단위 변환 정확도 |
| `gap/` | 갭 재현율(탐지율), 대조군 오탐률 |
| `boundary/` | 임계 경계 사례(G01) |
| `error_detection/` | 오류 의심 탐지, 파일 단위 차단 적용 여부(E01) |

## 규칙

- 파일 이름: `날짜_회차_세트.json` (예: `20261118_1차_S02연간60.json`). 실측이 아닌 참고값은 `참고예상치`를 이름에 넣고 `run.kind`를 `reference_estimate`로 한다.
- 내용: 요약 수치만. 현업 코드 형태의 값(팀코드·예산코드 등)과 줄 키가 든 덤프·CSV는 이 폴더에 두지 않는다. 덤프는 저장소 밖(`synthetic-data/measure_*`)에서 팀 안 직접 전달만 한다.
- 형식은 OpenAPI `Metric`의 9개 필드 + `status`·`note`(추가 제안)다. **임시 제안이며 D-22 확정 전에는 바뀔 수 있다.** `mlflow_run_id`는 null이다(MVP 기간, PM 11/17 결정).
- `status`: `measured`(측정), `no_case`(해당 사례 없음), `unmeasured`(미측정), `reference`(참고값).
- 측정 방법: BE 적재 서비스·갭 엔진을 로컬에서 실행한 뒤 `evaluate_parser.py`로 채점했다. 인증·API 경로는 거치지 않았다.
