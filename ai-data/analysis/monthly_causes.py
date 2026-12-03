"""월간 변동 원인 화면 응답: 원인 → 조직 → 계정.

금액은 모두 천원 정수, 이익 영향 기준(매출 = 실적 − 계획, 비용 = 계획 − 실적).
원인 합계 = 조직 합계 = 계정 합계, 원인 합계 + 소명 없음 = 영업이익 차이를 응답 모델이 검증한다.
응답 타입은 BE·FE 연동이 확정되면 contracts.py로 옮긴다.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict, StrictInt, model_validator

from contracts import (
    ApprovalStatus, ClusterGroup, ClusterScope, ExplanationDoc, ImpactNature, MonthlyPnl, ReasonTag, SheetType,
    YearMonth,
)
from llm_client import LLMClient
from reason_tagger_cluster import profit_impact_of, run_tagging_and_clustering

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class OperatingProfit(BaseModel):
    model_config = _FROZEN
    base_amount: StrictInt
    curr_amount: StrictInt
    profit_impact: StrictInt


class CauseLinkView(BaseModel):
    model_config = _FROZEN
    org_id: str
    org_name: str
    account_code: str
    account_name: str
    sheet_type: SheetType
    profit_impact: StrictInt
    plan_change: StrictInt  # 실적 − 계획 방향의 이 원인 몫
    cell_base_amount: StrictInt
    cell_curr_amount: StrictInt
    doc_ids: tuple[str, ...]


class CauseView(BaseModel):
    model_config = _FROZEN
    cause_id: str
    name: str
    profit_impact: StrictInt
    scope: ClusterScope
    summary: str
    primary_tag: ReasonTag
    impact_nature: ImpactNature
    evidence_doc_ids: tuple[str, ...]
    links: tuple[CauseLinkView, ...]


class ImpactTotal(BaseModel):
    model_config = _FROZEN
    id: str
    name: str
    profit_impact: StrictInt


class UnexplainedCell(BaseModel):
    model_config = _FROZEN
    org_id: str
    org_name: str
    account_code: str
    account_name: str
    sheet_type: SheetType
    profit_impact: StrictInt


class MonthlyCauseReport(BaseModel):
    model_config = _FROZEN
    year_month: YearMonth
    operating_profit: OperatingProfit
    causes: tuple[CauseView, ...]
    unexplained: tuple[UnexplainedCell, ...]
    orgs: tuple[ImpactTotal, ...]
    accounts: tuple[ImpactTotal, ...]

    @model_validator(mode="after")
    def _check_reconciliation(self) -> "MonthlyCauseReport":
        causes = sum(cause.profit_impact for cause in self.causes)
        if not causes == _total(self.orgs) == _total(self.accounts):
            raise ValueError("원인 합계, 조직 합계, 계정 합계가 서로 다릅니다")
        if causes + _total(self.unexplained) != self.operating_profit.profit_impact:
            raise ValueError("원인 합계 + 소명 없음이 영업이익 차이와 다릅니다")
        return self


def _total(items: Iterable[BaseModel]) -> int:
    return sum(item.profit_impact for item in items)


def _month_cells(pnl: Sequence[MonthlyPnl], year_month: str) -> dict[tuple[str, str], MonthlyPnl]:
    cells: dict[tuple[str, str], MonthlyPnl] = {}
    for row in pnl:
        if row.year_month != year_month:
            continue
        key = (row.org_id, row.account_code)
        if key in cells:
            raise ValueError(f"손익표에 같은 칸이 두 번 있습니다: {key}")
        cells[key] = row
    return cells


def _month_docs(docs: Sequence[ExplanationDoc], cells: dict[tuple[str, str], MonthlyPnl], year_month: str,
                ) -> list[ExplanationDoc]:
    """그 달·반려 제외 소명만 남기고, 금액은 손익표 칸 차이로 맞춘다(BE 소명 금액 = 칸 차이)."""
    kept = []
    for doc in docs:
        meta = doc.metadata
        if meta.year_month != year_month or meta.approval_status is ApprovalStatus.REJECTED:
            continue
        row = cells.get((meta.org_id, meta.account_code))
        if row is None:
            raise ValueError(f"손익표에 없는 칸의 소명입니다: {doc.doc_id}")
        kept.append(doc.model_copy(update={"metadata": meta.model_copy(update={"gap_amount": row.gap_amount})}))
    return kept


def _strip_row_code(code: str) -> str:
    """다중 행 계정의 행별 가상 코드(`계정#row:해시`)에서 화면에 보일 계정 코드만 남긴다."""
    return code.split("#row:", 1)[0]


def _merge_links(first: CauseLinkView, second: CauseLinkView) -> CauseLinkView:
    return first.model_copy(update={
        "profit_impact": first.profit_impact + second.profit_impact,
        "plan_change": first.plan_change + second.plan_change,
        "cell_base_amount": first.cell_base_amount + second.cell_base_amount,
        "cell_curr_amount": first.cell_curr_amount + second.cell_curr_amount,
        "doc_ids": tuple(dict.fromkeys(first.doc_ids + second.doc_ids)),
    })


def _cause_links(group: ClusterGroup, cells: dict[tuple[str, str], MonthlyPnl]) -> tuple[CauseLinkView, ...]:
    """원인 묶음의 연결을 계정 단위로 돌려준다(같은 조직·계정의 행별 연결은 하나로 합친다)."""
    merged: dict[tuple[str, str, SheetType], CauseLinkView] = {}
    for link in group.links:
        row = cells[(link.org_id, link.account_code)]
        view = CauseLinkView(
            org_id=link.org_id, org_name=row.org_name, account_code=_strip_row_code(link.account_code),
            account_name=row.account_name, sheet_type=link.sheet_type, profit_impact=link.profit_impact,
            plan_change=profit_impact_of(link.sheet_type, link.profit_impact),
            cell_base_amount=row.base_amount, cell_curr_amount=row.curr_amount, doc_ids=link.doc_ids,
        )
        key = (view.org_id, view.account_code, view.sheet_type)
        merged[key] = _merge_links(merged[key], view) if key in merged else view
    return tuple(merged.values())


def _cause_view(group: ClusterGroup, cells: dict[tuple[str, str], MonthlyPnl]) -> CauseView:
    return CauseView(
        cause_id=group.cluster_id, name=group.title, profit_impact=group.profit_impact, scope=group.scope,
        summary=group.common_cause, primary_tag=group.primary_tag, impact_nature=group.impact_nature,
        evidence_doc_ids=group.doc_ids, links=_cause_links(group, cells),
    )


def _unexplained_cells(
    cells: dict[tuple[str, str], MonthlyPnl], explained: set[tuple[str, str]],
) -> tuple[UnexplainedCell, ...]:
    """소명 없는 칸의 차이를 계정 단위로 합산한다(다중 행 계정의 행들은 하나로 나온다)."""
    first: dict[tuple[str, str, SheetType], MonthlyPnl] = {}
    impacts: dict[tuple[str, str, SheetType], int] = defaultdict(int)
    for key, row in sorted(cells.items()):
        if key in explained:
            continue
        account = (row.org_id, _strip_row_code(row.account_code), row.sheet_type)
        first.setdefault(account, row)
        impacts[account] += profit_impact_of(row.sheet_type, row.gap_amount)
    return tuple(
        UnexplainedCell(org_id=key[0], org_name=first[key].org_name, account_code=key[1],
                        account_name=first[key].account_name, sheet_type=key[2], profit_impact=impact)
        for key, impact in impacts.items() if impact != 0
    )


def _totals(causes: Sequence[CauseView], key: str, name: str) -> tuple[ImpactTotal, ...]:
    amounts: dict[str, int] = defaultdict(int)
    names: dict[str, str] = {}
    for link in (link for cause in causes for link in cause.links):
        amounts[getattr(link, key)] += link.profit_impact
        names[getattr(link, key)] = getattr(link, name)
    return tuple(ImpactTotal(id=k, name=names[k], profit_impact=amounts[k]) for k in sorted(amounts))


def build_monthly_causes(
    pnl: Sequence[MonthlyPnl], docs: Sequence[ExplanationDoc], llm_client: LLMClient, *,
    year_month: str, use_embeddings: bool = True,
) -> MonthlyCauseReport:
    """그 달 손익표와 소명으로 원인 → 조직 → 계정 응답을 만든다.

    LLM 호출: 태깅 ceil(소명 수 / 10)회 + 임베딩 1회(use_embeddings=False면 0회).
    전파 예외: ValueError(손익표 칸 중복·손익표에 없는 칸의 소명), LLMBudgetExceeded.
    """
    cells = _month_cells(pnl, year_month)
    month_docs = _month_docs(docs, cells, year_month)
    _, groups = run_tagging_and_clustering(month_docs, llm_client, use_embeddings=use_embeddings)
    causes = tuple(sorted((_cause_view(group, cells) for group in groups), key=lambda c: -abs(c.profit_impact)))
    explained = {(doc.metadata.org_id, doc.metadata.account_code) for doc in month_docs}
    unexplained = _unexplained_cells(cells, explained)
    base = sum(profit_impact_of(row.sheet_type, row.base_amount) for row in cells.values())
    curr = sum(profit_impact_of(row.sheet_type, row.curr_amount) for row in cells.values())
    return MonthlyCauseReport(
        year_month=year_month,
        operating_profit=OperatingProfit(base_amount=base, curr_amount=curr, profit_impact=curr - base),
        causes=causes, unexplained=unexplained,
        orgs=_totals(causes, "org_id", "org_name"), accounts=_totals(causes, "account_code", "account_name"),
    )
