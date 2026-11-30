# P2 F6 개발 평가셋 (`mock_data/p2_f6_eval/`)

담당 B가 `ai-data/analysis/audit/` 구현·회귀 검증용으로 제작한 100% 가상 합성 개발셋입니다.
(확인 세트 `mock_data/p2_f6_eval_holdout/`과는 완전히 독립된 별도 데이터입니다.)

## 구성 (`cases.json`, 총 15건)

| Case ID | 검증 대상 | 기대 경고 | 기대 재분류 |
| :--- | :--- | :--- | :---: |
| `F6_DEV_01` | `CHRONIC_ONE_OFF` 발동 (`t-6~t-1` 유사 `#일회성` 2건) | `CHRONIC_ONE_OFF` | `True` |
| `F6_DEV_02` | `CHRONIC_ONE_OFF` 창 경계 (`t-7` 제외 → 1건만 유효) | 없음 | `False` |
| `F6_DEV_03` | `CHRONIC_ONE_OFF` 승인 필터 (`UNAPPROVED` 제외) | 없음 | `False` |
| `F6_DEV_04` | `CHRONIC_ONE_OFF` 다른 사건 유형 (유사도 < 0.62) | 없음 | `False` |
| `F6_DEV_05` | 원래 `구조적_경상` 소명 + 당월 `#일회성` 태그 (당월 `claimed_nature`만 판정) | 없음 | `False` |
| `F6_DEV_06` | `ZOMBIE_TIMING` 발동 (`t-2`, `t-1` 인접 동일 부호, 회수 0) | `ZOMBIE_TIMING` | `True` |
| `F6_DEV_07` | `ZOMBIE_TIMING` 비인접 (`t-3`, `t-1` 공백) | 없음 | `False` |
| `F6_DEV_08` | `ZOMBIE_TIMING` 반대 부호 `#이연회수` 존재 | 없음 | `False` |
| `F6_DEV_09` | `ZOMBIE_TIMING` `MonthlyPnl` 갭 부호 불일치 | 없음 | `False` |
| `F6_DEV_10` | `PHANTOM_REVERSAL` 발동 (전월 갭 부재, 비재분류·빈 근거) | `PHANTOM_REVERSAL` | `False` |
| `F6_DEV_11` | `PHANTOM_REVERSAL` 발동 (50% 미만 경계 `4999 * 2 < 10000`) | `PHANTOM_REVERSAL` | `False` |
| `F6_DEV_12` | `PHANTOM_REVERSAL` 정상 (50% 정확 경계 `5000 * 2 == 10000`) | 없음 | `False` |
| `F6_DEV_13` | 역분개 게이트 Tier 1-A 제외 (`ONEOFF_EXCLUDED`) | 없음 | `False` |
| `F6_DEV_14` | 역분개 게이트 혼재 (`CONFLICT_MIXED_ACCOUNTING_REVIEW`) | 없음 | `False` |
| `F6_DEV_15` | `CHRONIC_ONE_OFF` 미발동 (동일 셀·창·임베딩, `#일회성` 태그 없음) | 없음 | `False` |

- 모든 금액은 천원(`KRW_THOUSAND`) 정수이며, 현업 원본·실명·회사명을 포함하지 않습니다.
- 테스트 실행: `env -u OPENAI_API_KEY .venv/bin/python -m pytest ai-data/analysis/tests/audit -q`
