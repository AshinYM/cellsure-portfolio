"""P2 F6 과거 이력 대조 감사 패키지 (담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 공개 함수 1개(`audit_explanation`),
반환 타입(`AuditResult`), 채점기용 상수(`DEFAULT_SIM_THRESHOLD`)만
`__all__`로 노출한다.
"""
from audit.nature_auditor import DEFAULT_SIM_THRESHOLD, audit_explanation
from audit.schemas import AuditResult

__all__ = [
    "AuditResult",
    "DEFAULT_SIM_THRESHOLD",
    "audit_explanation",
]
