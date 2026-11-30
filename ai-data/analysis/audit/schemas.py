"""P2 F6 감사 패키지 내부 입출력 스키마 (담당 B, CELL-207).

공용 감사 경고·이력 타입(`AuditAlertCode`·`AuditSeverity`·`AuditHistoryRef`·`AuditAlert`)은
`contracts.py`로 승격하여 단일 정의를 유지하고, `audit/schemas.py`는 이를 재노출한다.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, model_validator

from contracts import (
    AuditAlert,
    AuditAlertCode,
    AuditHistoryRef,
    AuditSeverity,
    ImpactNature,
    NonEmpty,
    YearMonth,
)
from gates import ReversalGateDecision


class AuditResult(BaseModel):
    """F6 감사 최종 결과 (확인 세트 expected 필드와 1:1 대응)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    org_id: NonEmpty
    account_code: NonEmpty
    year_month: YearMonth
    claimed_nature: ImpactNature
    audited_nature: ImpactNature
    is_reclassified_to_structural: bool
    alert_codes: tuple[AuditAlertCode, ...] = ()
    alerts: tuple[AuditAlert, ...] = ()
    reversal_gate_decision: ReversalGateDecision
    exempt_missing_recovery_month: bool
    requires_mixed_accounting_review: bool
    evidence_doc_ids: tuple[NonEmpty, ...] = ()

    @model_validator(mode="after")
    def _check_consistency(self) -> "AuditResult":
        expected_codes = tuple(sorted((a.code for a in self.alerts), key=lambda c: c.value))
        if self.alert_codes != expected_codes:
            raise ValueError("alert_codes는 alerts의 코드 목록을 정렬한 값과 일치해야 합니다")
        expected_reclassified = (
            self.audited_nature is ImpactNature.RECURRING
            and self.claimed_nature is not ImpactNature.RECURRING
        )
        if self.is_reclassified_to_structural != expected_reclassified:
            raise ValueError(
                "is_reclassified_to_structural이 claimed_nature·audited_nature와 일치하지 않습니다"
            )
        if self.alert_codes == (AuditAlertCode.PHANTOM_REVERSAL,):
            if self.is_reclassified_to_structural:
                raise ValueError("PHANTOM_REVERSAL 단독 발동은 구조적_경상으로 재분류할 수 없습니다")
            if self.evidence_doc_ids:
                raise ValueError("PHANTOM_REVERSAL 단독 발동은 evidence_doc_ids가 비어 있어야 합니다")
        return self
