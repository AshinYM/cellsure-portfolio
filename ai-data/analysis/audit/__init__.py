"""P2 F6 과거 이력 대조 감사 패키지 (담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 공개 함수 1개(`audit_explanation`)만 노출한다.
"""
from audit.nature_auditor import audit_explanation

__all__ = ["audit_explanation"]
