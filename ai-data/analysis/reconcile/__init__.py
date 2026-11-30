"""P2 F5 소명 금액 정합성 검증 패키지 (담당 A 소유 · masking/labeling 담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 공개 함수 1개(`reconcile_explanation`)만 노출한다.
"""
from reconcile.pipeline import reconcile_explanation

__all__ = ["reconcile_explanation"]
