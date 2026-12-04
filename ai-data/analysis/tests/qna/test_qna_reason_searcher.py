"""PR 1a: Tier-2 소명 검색 전용 인자 `reason_searcher` 분리 테스트(실제 LLM·외부 API 호출 없음)."""
from __future__ import annotations

from typing import Any

import pytest

import qna.service as service_mod
from contracts import ApprovalStatus, ExplanationDoc, ExplanationMeta, MonthlyPnl, SheetType, ValueType
from decimal import Decimal
from llm_client import LLMBudgetExceeded
from qna import build_qna_tools
from qna.schemas import QnARequestContext, ToolStatus

SEARCH_ARGS = {
    "query_text": "프로모션",
    "org_ids": ["ORG_01"],
    "year_month_from": "2026-07",
    "year_month_to": "2026-09",
    "account_codes": ["5200"],
}


def _ctx(*, include_unapproved: bool = False) -> QnARequestContext:
    return QnARequestContext(
        user_query="2026년 9월 1사업부 판촉비 변동 원인을 알려줘",
        allowed_org_ids=frozenset({"ORG_01"}),
        base_version_id="v2.1",
        requested_org_ids=("ORG_01",),
        requested_year_months=("2026-09",),
        can_view_unapproved=include_unapproved,
        include_unapproved=include_unapproved,
        include_unapproved_reason="EXPLANATION_VERIFICATION" if include_unapproved else None,
    )


def _doc(doc_id: str = "DOC-MEM-1", text: str = "신규 프로모션 집행으로 판촉비가 증가했습니다.") -> ExplanationDoc:
    return ExplanationDoc(
        doc_id=doc_id,
        text=text,
        metadata=ExplanationMeta(
            org_id="ORG_01", org_name="1사업부", account_code="5200", sheet_type=SheetType.OPEX,
            year_month="2026-09", gap_amount=3_000_000, tags=["#프로모션"],
            approval_status=ApprovalStatus.APPROVED,
        ),
    )


def _record(
    rid: str, *, org_id: str = "ORG_01", year_month: str = "2026-09", account_code: str = "5200",
    status: str = "APPROVED", document: str = "검색기 프로모션 소명입니다.",
) -> dict[str, Any]:
    return {
        "id": rid,
        "document": document,
        "metadata": {
            "org_id": org_id, "org_name": "조직", "account_code": account_code,
            "year_month": year_month, "approval_status": status,
        },
    }


class _Embedder:
    def __init__(self, exc: Exception | None = None) -> None:
        self.exc = exc
        self.calls = 0

    def embed_texts(self, texts: list[str]) -> list[list[int]]:
        self.calls += 1
        if self.exc is not None:
            raise self.exc
        return [[1] for _ in texts]


class _Searcher:
    def __init__(self, records: list[dict[str, Any]] | None = None, exc: Exception | None = None) -> None:
        self.records = records or []
        self.exc = exc
        self.kwargs: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.kwargs.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return self.records


def _search(searcher: Any, *, client: Any = None, ctx: QnARequestContext | None = None, docs: Any = ()) -> Any:
    tools = build_qna_tools(explanations=docs, llm_client=client, reason_searcher=searcher)
    return tools["search_explanations_and_issues"](dict(SEARCH_ARGS), ctx or _ctx())


def _ids(res: Any) -> list[str]:
    return [d.doc_id for d in res.evidence_docs]


def test_사후_필터가_권한_밖_기간_밖_미승인_레코드를_제거한다() -> None:
    searcher = _Searcher([
        _record("OK-1"),
        _record("BAD-ORG", org_id="ORG_02"),
        _record("BAD-PERIOD", year_month="2026-12"),
        _record("BAD-UNAPP", status="UNAPPROVED"),
        _record("BAD-ACC", account_code="9999"),
    ])
    res = _search(searcher, client=_Embedder(), docs=[_doc()])
    assert res.status is ToolStatus.OK
    assert _ids(res) == ["OK-1"]
    kw = searcher.kwargs[0]
    assert kw["query_embedding"] == [1] and kw["org_ids"] == ("ORG_01",)
    assert kw["year_month_from"] == "2026-07" and kw["year_month_to"] == "2026-09"
    assert kw["account_codes"] == frozenset({"5200"}) and kw["top_k"] == 5


def test_검색기_원본_0건이면_인메모리_단어_검색으로_폴백한다() -> None:
    res = _search(_Searcher([]), client=_Embedder(), docs=[_doc()])
    assert res.status is ToolStatus.OK and _ids(res) == ["DOC-MEM-1"]


def test_사후_필터_후_0건이면_인메모리로_폴백한다() -> None:
    searcher = _Searcher([_record("BAD-ORG", org_id="ORG_02"), _record("BAD-ACC", account_code="9999")])
    res = _search(searcher, client=_Embedder(), docs=[_doc()])
    assert _ids(res) == ["DOC-MEM-1"]


def test_폴백도_비면_데이터없음을_반환한다() -> None:
    res = _search(_Searcher([_record("BAD-ORG", org_id="ORG_02")]), client=_Embedder(), docs=())
    assert res.status is ToolStatus.NO_DATA_FOUND


@pytest.mark.parametrize("exc", [RuntimeError("boom"), TimeoutError("slow")])
def test_검색기_일반_예외는_인메모리로_폴백한다(exc: Exception) -> None:
    res = _search(_Searcher(exc=exc), client=_Embedder(), docs=[_doc()])
    assert _ids(res) == ["DOC-MEM-1"]


def test_임베딩_일반_예외도_인메모리로_폴백하고_검색기는_부르지_않는다() -> None:
    searcher = _Searcher([_record("OK-1")])
    res = _search(searcher, client=_Embedder(RuntimeError("boom")), docs=[_doc()])
    assert _ids(res) == ["DOC-MEM-1"] and searcher.kwargs == []


def test_예산_초과는_폴백하지_않고_전파한다() -> None:
    with pytest.raises(LLMBudgetExceeded):
        _search(_Searcher([_record("OK-1")]), client=_Embedder(LLMBudgetExceeded("cap")), docs=[_doc()])
    with pytest.raises(LLMBudgetExceeded):
        _search(_Searcher(exc=LLMBudgetExceeded("cap")), client=_Embedder(), docs=[_doc()])


def test_미승인_포함_검증이면_검색기를_부르지_않는다() -> None:
    searcher, client = _Searcher([_record("OK-1")]), _Embedder()
    res = _search(searcher, client=client, ctx=_ctx(include_unapproved=True), docs=[_doc()])
    assert searcher.kwargs == [] and client.calls == 0
    assert _ids(res) == ["DOC-MEM-1"]


def test_llm_client가_없으면_검색기를_부르지_않는다() -> None:
    searcher = _Searcher([_record("OK-1")])
    res = _search(searcher, client=None, docs=[_doc()])
    assert searcher.kwargs == [] and _ids(res) == ["DOC-MEM-1"]


def test_reason_searcher가_없으면_기존_동작과_같다() -> None:
    res = _search(None, client=_Embedder(), docs=[_doc()])
    assert _ids(res) == ["DOC-MEM-1"]


def test_reconcile은_reason_searcher를_부르지_않고_vector_store만_전달한다() -> None:
    seen: dict[str, Any] = {}

    def builder(**kwargs: Any) -> Any:
        seen.update(kwargs)
        raise LookupError

    pnl = MonthlyPnl(
        fiscal_year=2026, month=9, year_month="2026-09", value_type=ValueType.ACTUAL, org_id="ORG_01",
        org_name="1사업부", sheet_type=SheetType.OPEX, account_code="5200", account_name="판촉비",
        curr_amount=100, base_amount=80, gap_amount=20, gap_rate=Decimal("0.2500"),
    )
    searcher = _Searcher([_record("OK-1")])
    tools = build_qna_tools(
        monthly_pnl=[pnl], explanations=[_doc()], r_prime_builder=builder,
        llm_client=_Embedder(), reason_searcher=searcher,
    )
    tools["reconcile_explanation_and_classify"](
        {"org_id": "ORG_01", "account_code": "5200", "year_month": "2026-09"}, _ctx(),
    )
    assert seen["vector_store"] is None and "reason_searcher" not in seen
    assert searcher.kwargs == []


def test_run_qna_request가_reason_searcher를_도구_생성으로_전달한다(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: list[Any] = []

    def fake_build(**kwargs: Any) -> dict[str, Any]:
        captured.append(kwargs.get("reason_searcher", "MISSING"))
        raise StopIteration

    monkeypatch.setattr(service_mod, "build_qna_tools", fake_build)
    marker, ctx = _Searcher(), _ctx()
    for kwargs, expected in (({"reason_searcher": marker}, marker), ({}, None)):
        with pytest.raises(StopIteration):
            service_mod.run_qna_request(
                ctx, monthly_pnl=(), explanations=(), llm_client=_Embedder(), **kwargs  # type: ignore[arg-type]
            )
        assert captured[-1] is expected
