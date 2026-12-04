"""F8 DB 수치 대조 검산 & Markdown 렌더링 (수치는 전부 Python 계산값 슬롯 바인딩)."""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from decimal import Decimal

from contracts import ApprovalStatus, MonthlyPnl, gap_rate_of
from gap_ranker_contrib import to_eok

from .diagnostics import build_account_trend, index_pnl_by_cell
from .models import AccountPlanActualTrend, AnnualPlanAdviceReport, RecurringCauseRow

APPROVAL_BADGES = {ApprovalStatus.UNAPPROVED: " [미승인]", ApprovalStatus.REJECTED: " [반려]"}


def _trend_errors(
    trend: AccountPlanActualTrend,
    pnl_by_account: Mapping[tuple[str, str], Sequence[MonthlyPnl]],
) -> list[str]:
    key = f"{trend.org_id}|{trend.account_code}"
    source_rows = pnl_by_account.get((trend.org_id, trend.account_code))
    if not source_rows:
        return [f"TREND_MISSING_SOURCE:{key}"]
    expected = build_account_trend(trend.org_id, trend.account_code, source_rows)
    checks = [
        ("TREND_MONTH_COUNT_MISMATCH", trend.month_count == expected.month_count),
        ("TREND_BASE_MISMATCH", trend.annual_base_amount == expected.annual_base_amount),
        ("TREND_CURR_MISMATCH", trend.annual_curr_amount == expected.annual_curr_amount),
        ("TREND_GAP_MISMATCH", trend.annual_gap_amount == expected.annual_gap_amount),
        ("TREND_RATE_MISMATCH", trend.annual_gap_rate == expected.annual_gap_rate),
        (
            "TREND_DIRECTION_MONTHS_MISMATCH",
            trend.over_plan_months == expected.over_plan_months
            and trend.under_plan_months == expected.under_plan_months,
        ),
        ("TREND_MONTHLY_POINTS_MISMATCH", trend.monthly_points == expected.monthly_points),
    ]
    expected_norm_curr = trend.annual_curr_amount - trend.one_off_gap_amount - trend.timing_gap_amount
    expected_norm_gap = expected_norm_curr - trend.annual_base_amount
    checks += [
        ("TREND_NORMALIZED_CURR_MISMATCH", trend.normalized_curr_amount == expected_norm_curr),
        ("TREND_NORMALIZED_GAP_MISMATCH", trend.normalized_gap_amount == expected_norm_gap),
        (
            "TREND_NORMALIZED_RATE_MISMATCH",
            trend.normalized_gap_rate == gap_rate_of(trend.annual_base_amount, expected_norm_gap),
        ),
    ]
    return [f"{code}:{key}" for code, ok in checks if not ok]


def _cause_errors(
    cause: RecurringCauseRow,
    pnl_by_cell: Mapping[tuple[str, str, str], MonthlyPnl],
) -> list[str]:
    cells = [pnl_by_cell.get((cause.org_id, cause.account_code, ym)) for ym in cause.months]
    if not all(cell is not None for cell in cells):
        return []
    errors: list[str] = []
    expected_gap = sum(cell.gap_amount for cell in cells if cell is not None)
    expected_abs = sum(abs(cell.gap_amount) for cell in cells if cell is not None)
    if cause.cumulative_gap_amount != expected_gap:
        errors.append(f"CAUSE_GAP_MISMATCH:{cause.group_key}")
    if cause.cumulative_abs_gap_amount != expected_abs:
        errors.append(f"CAUSE_ABS_GAP_MISMATCH:{cause.group_key}")
    return errors


def verify_advice_against_db(
    report: AnnualPlanAdviceReport,
    monthly_pnl: Sequence[MonthlyPnl],
) -> tuple[bool, tuple[str, ...]]:
    """리포트의 집계표·추이표 숫자가 원본 `monthly_pnl`과 일치하는지 검산한다.

    정상화 경상 체력은 원본 대조가 아니라 산식 일관성(실적 − 일회성 − 시점차)만 확인한다.
    """
    errors: list[str] = []
    window_set = set(report.window_months)
    pnl_by_cell = index_pnl_by_cell(monthly_pnl, window_set)
    pnl_by_account: dict[tuple[str, str], list[MonthlyPnl]] = defaultdict(list)
    for row in monthly_pnl:
        if row.year_month in window_set:
            pnl_by_account[(row.org_id, row.account_code)].append(row)

    for trend in report.account_trends:
        errors += _trend_errors(trend, pnl_by_account)

    for cause in report.recurring_causes:
        errors += _cause_errors(cause, pnl_by_cell)

    return len(errors) == 0, tuple(errors)


def _format_eok(krw_thousand: int, *, signed: bool = False) -> str:
    value = to_eok(krw_thousand)
    return f"{value:+,.2f}억원" if signed else f"{value:,.2f}억원"


def _format_rate(rate: Decimal | None) -> str:
    return "해당 없음" if rate is None else f"{rate:+.2%}"


def _cause_table(report: AnnualPlanAdviceReport) -> list[str]:
    if not report.recurring_causes:
        return ["- 집계 기간 내 반복 기준을 충족하는 소명 사유가 없습니다."]
    lines = [
        "| 순위 | 조직 | 계정 | 사유 태그 | 대표 지속성 | 군집 방식 | 반복 월수 | 누적 갭(억원) | 절대 갭 합계(억원) | 근거 각주 |",
        "| :---: | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for idx, row in enumerate(report.recurring_causes, 1):
        mode_label = {"SEMANTIC_CLUSTER": "의미 군집", "TAG_EXACT": "태그 일치", "TEXT_EXACT": "원문 일치"}[row.grouping_mode]
        lines.append(
            f"| {idx} | {row.org_name} | {row.account_name} | {row.primary_tag.value} | "
            f"{row.dominant_impact_nature.value} | {mode_label} | {row.repeat_month_count}개월 | "
            f"{_format_eok(row.cumulative_gap_amount, signed=True)} | "
            f"{_format_eok(row.cumulative_abs_gap_amount)} | {', '.join(row.citation_ids)} |"
        )
    lines += [
        "",
        "> 누적 갭은 해당 월 조직×계정 셀 갭의 합이며 원인별 귀속 금액이 아닙니다. "
        "같은 계정의 여러 원인이 같은 달을 공유하면 금액이 원인마다 중복 표시됩니다.",
    ]
    return lines


def _trend_table(report: AnnualPlanAdviceReport) -> list[str]:
    if not report.account_trends:
        return ["- 해당 조직·계정의 월별 손익 추이 데이터가 없습니다."]
    lines = [
        "| 조직 | 계정 | 연간 계획 | 연간 실적 | 연간 갭 (괴리율) | 정상화 경상 실적 (일회성·시점차 제외) | 진단 플래그 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :--- |",
    ]
    for trend in report.account_trends:
        diag = ", ".join(trend.bias_diagnosis.qualitative_flags) or "특이 편향 없음"
        lines.append(
            f"| {trend.org_name} | {trend.account_name} | "
            f"{_format_eok(trend.annual_base_amount)} | {_format_eok(trend.annual_curr_amount)} | "
            f"{_format_eok(trend.annual_gap_amount, signed=True)} ({_format_rate(trend.annual_gap_rate)}) | "
            f"{_format_eok(trend.normalized_curr_amount)} ({_format_rate(trend.normalized_gap_rate)}) | {diag} |"
        )
    lines += [
        "",
        "> 연말 분기 쏠림·연말 집중 집행은 창 안에 1~12월이 모두 있는 회계연도에서만, "
        "연초 급감은 직전 회계연도 10~12월 실적이 있을 때만 진단합니다.",
    ]
    return lines


def render_markdown(report: AnnualPlanAdviceReport) -> str:
    """연간 반복 원인 집계표 · 정상화 경상 체력 및 편향 진단 · 근거 각주 제언 · 원문 각주를 Markdown으로 렌더링한다."""
    lines: list[str] = [
        f"# 연간 반복 원인 정리 및 차년도 계획 제언 ({report.start_month} ~ {report.end_month})",
        "",
        "> 본 리포트의 모든 수치는 DB/코드 집계 결과이며, **차년도 계획값은 자동 수정하지 않습니다.**",
        "",
        "## 1. 연간 반복 원인 상위군 집계표",
        *_cause_table(report),
        "",
        "## 2. 대상 조직·계정 계획 대비 실적 추이 및 경상 체력·편향 진단 (12개월 누적)",
        *_trend_table(report),
        "",
        "## 3. 차년도 캘린더·영업일수 변동 참고 (월별 배분용)",
        f"- {report.next_year_calendar.summary_note}",
        "",
        "## 4. 차년도 경영계획 제언 (근거 각주 포함)",
    ]
    if not report.advice_items:
        lines.append("- 반복 원인이 없어 제언을 생성하지 않았습니다.")
    for item in report.advice_items:
        lines.append(
            f"- **{item.org_name} · {item.account_name} ({item.primary_tag.value} / {item.dominant_impact_nature.value}):** "
            f"{item.rendered_advice}"
        )

    lines += ["", "## 5. 근거 각주 원문 목록"]
    if not report.citations:
        lines.append("- 참조된 소명 각주가 없습니다.")
    for citation in report.citations:
        quote = citation.evidence_quote.strip() or citation.normalized_cause
        badge = APPROVAL_BADGES.get(citation.approval_status, "")
        lines.append(
            f"- **[{citation.ref_id}]**{badge} `{citation.doc_id}` ({citation.year_month}, "
            f"{citation.org_name} · {citation.account_name}): {quote}"
        )

    status_label = "통과" if report.db_verification_passed else f"실패 ({', '.join(report.db_verification_errors)})"
    lines += ["", "---", f"- DB 수치 대조 검산: **{status_label}**"]
    return "\n".join(lines)
