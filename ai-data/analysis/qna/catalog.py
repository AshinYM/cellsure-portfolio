"""4.6.6(CELL-191) QnA 오케스트레이터용 비금액 대응표(카탈로그) 빌더 (`qna/catalog.py`, 담당 B).

- 조직 ID↔이름(`org_names`)은 `ctx.allowed_org_ids`에 속한 권한 조직만 노출한다.
- 계정 코드↔이름(`account_names`)은 `qna/tools.py`의 `account_names`와 동일한 기준(전체 손익 행 합집합)으로 생성한다.
- 버전 목록(`versions`)은 `ctx.include_unapproved=False`일 때 승인본만 노출한다.
- 금액·수치·소명 원문은 절대 포함하지 않는다.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from contracts import ApprovalStatus, MonthlyPnl
from qna.schemas import QnARequestContext


def build_qna_catalog(
    monthly_pnl: Sequence[MonthlyPnl],
    ctx: QnARequestContext,
    *,
    version_pnl_map: Mapping[str, Sequence[MonthlyPnl]] | None = None,
    version_approval_statuses: Mapping[str, ApprovalStatus] | None = None,
) -> dict[str, object]:
    """손익 행과 요청 컨텍스트로부터 비금액 대응표(권한 조직·계정·허용 버전)를 생성한다."""
    all_rows: list[MonthlyPnl] = list(monthly_pnl)
    if version_pnl_map is not None:
        for rows in version_pnl_map.values():
            all_rows.extend(rows)

    org_names = {r.org_id: r.org_name for r in all_rows if r.org_id in ctx.allowed_org_ids}
    account_names = {r.account_code: r.account_name for r in all_rows}
    status_map = version_approval_statuses or {}
    if ctx.include_unapproved:
        ver_keys = set(version_pnl_map.keys()) if version_pnl_map else set()
        versions = sorted(ver_keys | set(status_map.keys()) | {ctx.base_version_id})
    else:
        approved = {v for v, st in status_map.items() if st is ApprovalStatus.APPROVED}
        versions = sorted(approved | {ctx.base_version_id})
    return {"org_names": org_names, "account_names": account_names, "versions": versions}


__all__ = ["build_qna_catalog"]
