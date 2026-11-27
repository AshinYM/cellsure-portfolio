# 공용 13개월 합성 소명 데이터 (`mock_data/history_13m/`)

F8(`CELL-208` 연간 반복 원인 정리·내년 계획 제언), P2 F6(`CELL-207` 과거 다월 이력 대조), `4.6.2`(승인본·미승인·반려본 필터)가 공통으로 사용하는 13개월 합성 소명 이력입니다.

- **출처/보안**: 100% 가상 합성 문장이며, 금액·조직·계정·연월은 기존 합성 데이터 [`../monthly_pnl.json`](../monthly_pnl.json)과 천원 정수 단위로 1:1 일치합니다. 현업 원본·실명·회사명은 포함하지 않습니다.
- **기존 데이터 보존**: P1 테스트(`test_data_adapter.py`, `test_reason_tagger_cluster.py`) 회귀를 막기 위해 기존 [`../explanations.json`](../explanations.json)(`2026-10` 10건)은 수정하지 않았으며, 본 파일의 `2026-10` 10건은 기존 파일과 동일합니다.
- **로드 방법**: `LocalJsonSource(MOCK_DIR / "history_13m").explanations()`

## 구성 요약 (총 52건, `2025-10` ~ `2026-10` 전월 포함)

| 조직 × 계정 | 건수 | 포함 시나리오 | 주요 활용처 |
| :--- | :---: | :--- | :--- |
| `ORG_OPS` × `OPEX_03` (인건비) | 8 | 상시 교대 인력 증원으로 연중 계획 초과 (`APPROVED`) | F8 내년 인건비 기본선 상향 제언 |
| `ORG_OPS` × `REV_01` (제품매출) | 6 | 대형 고객사 정기 위탁 물량 지속 확대 (`APPROVED`) | F8 내년 매출 목표 상향 제언 |
| `ORG_MKT` × `OPEX_02` (광고선전비) | 6 | 매월 다른 이벤트명 `#일회성` 광고 반복 (`APPROVED`) | F6 `CHRONIC_ONE_OFF` · F8 연간 반복 원인 |
| `ORG_SALES` × `OPEX_01` (판매촉진비) | 6 | 대리점 `#일회성` 판촉 지원 반복 (`APPROVED`) | F6 `CHRONIC_ONE_OFF` · F8 연간 반복 원인 |
| `ORG_MKT` × `REV_01` (제품매출) | 6 | `2026-07`~`09` 3개월 연속 검수 지연 음수 이연 (`APPROVED`) | F6 `ZOMBIE_TIMING` · F8 반복 지연 |
| `ORG_SALES` × `OPEX_02` (광고선전비) | 6 | `2026-07`~`09` 3개월 연속 집행 이연 + `2026-06` `REJECTED` 1건 | F6 `ZOMBIE_TIMING` · `4.6.2` `[반려]` 필터 |
| `ORG_MKT` × `OPEX_03` (인건비) | 6 | 경력 채용 지연 지속 하회 + `2026-09` `UNAPPROVED` 1건 | F8 채용 계획 보정 · `4.6.2` `[미승인]` 필터 |
| `ORG_OPS` × `OPEX_01` (판매촉진비) | 5 | 판촉물 절감 + `2026-08` `UNAPPROVED` · `2026-09` `REJECTED` | `4.6.2` 승인 상태별 라벨 검증 |
| `2026-10` 단발 갭 3건 (`ORG_MKT`×`OPEX_01`, `ORG_SALES`×`OPEX_03`, `ORG_SALES`×`REV_01`) | 3 | 전월 갭 `0`, 당월(`2026-10`)만 갭 발생 (`APPROVED`) | 기존 P1 정합 + 전월 갭 없음 기준선 |

- **승인 상태 분포**: `APPROVED` 48건(13개월 전월 포함), `UNAPPROVED` 2건, `REJECTED` 2건.
