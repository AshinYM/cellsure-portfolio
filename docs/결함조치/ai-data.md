# 결함 조치 기록 — ai-data

작성 규칙과 양식은 [README](README.md)를 따릅니다. 새 기록은 이 파일 맨 아래에 이어 붙입니다.

## 2026-11-11 · AI/Data · 임계 프로필만 원 단위로 바뀌어 갭 탐지율 0%
- 관련 ID: CELL-85, PR #25, 커밋 91576be (소급 기록, 출처: PR #25, 커밋 91576be)
- 발생 현상: 양식·합성 샘플·정답표는 천원 기준인데 임계 프로필만 원 단위로 바뀌어 판정이 조용히 틀어지고 탐지율이 0%가 됨(11/11)
- 대상: `ai-data/answer_key_columns.py`, `generate_synthetic_opex.py`, `profile_loader.py`, `threshold_profile.json`
- 목적: 정답표와 임계로 갭 탐지를 평가
- 원래 의도한 결과: 모든 값과 임계가 같은 단위(천원)로 비교됨
- 해결방법 제안: 정규값 기준 단위를 천원으로 확정(11/11 재합의)하고 환산 지점을 없앰
- 실제 해결방법: 11/11 정답표의 원 단위 열과 환산 코드 제거(I-1 32 → 28열, I-2 22 → 19열), `threshold_profile.json`은 20000 / `KRW_THOUSAND`로 복구. 11/12 임계 로더가 `KRW_THOUSAND` 외 단위를 받으면 즉시 중단하도록 바꿔 재발 방지
- 검증 결과: `python3 -m unittest discover -s ai-data/tests` 22개(11/11)·28개(11/12) 통과. 다시 만든 정답표로 v1·v2 `verify` 불일치 0건, 기존 열 값 동일
