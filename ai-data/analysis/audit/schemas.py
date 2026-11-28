"""P2 F6 감사 패키지 내부 입출력 스키마 (담당 B, CELL-207).

패키지 경계 규칙(`AGENTS.md` 4장 3번)에 따라 감사 전용 결과 타입은 `audit/` 내부에 둔다.
추후 `report_r_prime_builder.py` 연동 시 필요하면 `contracts.py`로 승격한다.
"""
from __future__ import annotations

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, StrictInt, model_validator

from contracts import ImpactNature, NonEmpty, YearMonth
from gates import ReversalGateDecision


class AuditAlertCode(str, Enum):
    """F6 과거 이력 대조 감사 경고 코드 (1차 확정 3종, UNVERIFIED_SEASONAL 제외)."""

    CHRONIC_ONE_OFF = "CHRONIC_ONE_OFF"
    ZOMBIE_TIMING = "ZOMBIE_TIMING"
    PHANTOM_REVERSAL = "PHANTOM_REVERSAL"


class AuditSeverity(str, Enum):
    """F6 감사 경고 심각도."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"


class AuditHistoryRef(BaseModel):
    """감사 경고의 근거가 된 과거 승인 소명 이력 1건."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    doc_id: NonEmpty
    year_month: YearMonth
    gap_amount: StrictInt
    similarity: Decimal | None = None
    text: NonEmpty


class AuditAlert(BaseModel):
    """개별 감사 규칙 발동 경고."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: AuditAlertCode
    severity: AuditSeverity
    message: NonEmpty
    matched_history: tuple[AuditHistoryRef, ...] = ()

    @model_validator(mode="after")
    def _check_phantom_reversal_history(self) -> "AuditAlert":
        if self.code is AuditAlertCode.PHANTOM_REVERSAL and self.matched_history:
            raise ValueError("PHANTOM_REVERSAL 경고의 근거 이력 목록은 비어 있어야 합니다")
        return self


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
