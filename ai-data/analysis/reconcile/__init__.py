"""P2 F5 소명 금액 정합성 검증 패키지 (담당 A 소유 · masking/labeling/defect_detector 담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 공개 함수 1개(`reconcile_explanation`),
전파 예외 타입(`LabelingProtocolError`), 채점기용 프롬프트 해시 함수
(`prompt_and_fewshot_sha256`, `defect_prompt_sha256`)만 `__all__`로 노출한다.
"""
from reconcile.defect_detector import defect_prompt_sha256
from reconcile.labeling import LabelingProtocolError, prompt_and_fewshot_sha256
from reconcile.pipeline import reconcile_explanation

__all__ = [
    "LabelingProtocolError",
    "defect_prompt_sha256",
    "prompt_and_fewshot_sha256",
    "reconcile_explanation",
]
