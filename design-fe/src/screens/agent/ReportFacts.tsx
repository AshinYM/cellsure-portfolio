import type { AnnualInsightsData } from '../../api/annualInsights'
import type { ConsolidatedAggregate } from '../../api/schema'
import { PL_ACCOUNT } from '../../domain/annualPl'
import { VALUE_TYPE } from '../../domain/codes'
import { amountDifference, decimalAmount, formatAmount, formatDelta, formatMonthLong, sumAmounts } from '../../domain/format'
import { AnnualForecast, forecastFor } from '../insights/AnnualForecast'
import '../insights/insights.css'

type TableRow = { id: string; name: string; values: string[] }

function FactsTable({ title, headings, rows }: { title: string; headings: readonly string[]; rows: TableRow[] }) {
  return (
    <div className="agent-report-table-frame">
      <table className="agent-report-table">
        <caption><strong>{title}</strong><span>단위: 천원</span></caption>
        <thead><tr>{headings.map((heading) => <th key={heading} scope="col">{heading}</th>)}</tr></thead>
        <tbody>{rows.map(({ id, name, values }) => (
          <tr key={id}><th scope="row">{name}</th>{values.map((value, index) => <td key={headings[index + 1]}>{value}</td>)}</tr>
        ))}</tbody>
      </table>
    </div>
  )
}

/** 분석 월의 영업이익(월간 원인 operating_profit, 천원). 없으면 그 달 실적은 미집계로 둔다. */
export interface TargetProfit { plan: number; actual: number }

/**
 * 기준월 이전 달은 연결 합산 PLAN/ACTUAL, 기준월은 월간 원인 영업이익을 쓴다.
 * 진행 중인 기준월은 조직마다 승인본 시점이 달라 연결 합산의 ACTUAL·ESTIMATE가 갈라지므로 쓰지 않는다.
 */
export function MonthlyFacts({ data, target, current }: { data: ConsolidatedAggregate; target: string; current?: TargetProfit | null }) {
  const targetMonth = /^(\d{4})-(0[1-9]|1[0-2])$/.exec(target)
  if (!targetMonth) return null
  const end = Date.UTC(Number(targetMonth[1]), Number(targetMonth[2]) - 1, 1)
  const start = new Date(end)
  start.setUTCMonth(start.getUTCMonth() - 11)
  const firstMonth = start.toISOString().slice(0, 7)
  const amounts = new Map<string, { plan: string | null; actual: string | null }>()
  for (const row of data.values) {
    const month = row.period_month.slice(0, 7)
    if (row.account_key !== PL_ACCOUNT.PROFIT || month < firstMonth || month > target) continue
    if (month === target && row.value_type === VALUE_TYPE.ACTUAL) continue
    if (row.value_type !== VALUE_TYPE.PLAN && row.value_type !== VALUE_TYPE.ACTUAL) continue
    const values = amounts.get(month) ?? { plan: null, actual: null }
    values[row.value_type === VALUE_TYPE.PLAN ? 'plan' : 'actual'] = decimalAmount(row.consolidated_amount)
    amounts.set(month, values)
  }
  if (current) amounts.set(target, { plan: String(current.plan), actual: String(current.actual) })
  const rows = [...amounts].sort(([a], [b]) => a.localeCompare(b)).map(([month, { plan, actual }]) => ({
    id: month, name: formatMonthLong(month), values: [formatAmount(plan), actual == null ? '미집계' : formatAmount(actual), formatDelta(amountDifference(actual, plan))],
  }))
  if (!rows.length) return <p className="muted">조회한 회차의 연결 합산에 영업이익 계획·실적이 없습니다.</p>
  return (
    <>
      <FactsTable title="월별 영업이익 계획과 실적" headings={['기준월', '계획', '실적', '계획 대비']} rows={rows} />
      <p className="agent-report-source">자료 · 연결 합산의 영업이익 계정 중 기준월까지 최근 12개월 범위에 있는 값. 기준월은 월간 원인 분석의 영업이익</p>
    </>
  )
}

function completeSum(values: readonly string[]) {
  return values.length === 12 ? sumAmounts([...values]) : null
}

export function AnnualFacts({ data }: { data: AnnualInsightsData }) {
  const accounts = data.accounts.map((account) => {
    const gaps = account.history.flatMap(({ actual, plan }) => {
      const gap = amountDifference(actual, plan)
      return gap == null ? [] : [gap.replace(/^-/, '')]
    })
    return { account, comparable: gaps.length > 0, deviation: sumAmounts(gaps) }
  }).sort((a, b) => {
    if (a.comparable !== b.comparable) return a.comparable ? -1 : 1
    const comparison = amountDifference(b.deviation, a.deviation)!
    return comparison === '0' ? 0 : comparison.startsWith('-') ? -1 : 1
  })
  const first = accounts[0]?.account
  if (!first) return <p className="muted">이 회차의 차년도 계획 조회 결과가 없습니다.</p>
  const priorityRows = accounts.map(({ account, comparable, deviation }) => {
    const submitted = completeSum(account.submitted.map(({ amount }) => amount))
    const basis = completeSum(account.baseline?.months.map(({ baseline }) => baseline) ?? [])
    return { id: JSON.stringify([account.org_id, account.account_code]), name: `${account.org_name} · ${account.account_name}`,
      values: [formatAmount(comparable ? deviation : null), formatAmount(submitted), formatAmount(basis), formatDelta(amountDifference(submitted, basis))] }
  })
  const forecast = forecastFor(first, data.plan_year)
  const historical = forecast.actual.map(({ month, value, pastPlan }) => ({ id: month, name: formatMonthLong(month), values: [formatAmount(pastPlan), formatAmount(value), formatDelta(amountDifference(value, pastPlan))] }))
  const planned = forecast.plan.map(({ month, value, baseline, low, high }) => {
    const valueText = formatAmount(value)
    const range = low != null && high != null ? `${formatAmount(low)} ~ ${formatAmount(high)}` : '—'
    const below = amountDifference(value, low)
    const above = amountDifference(high, value)
    const status = below == null || above == null ? '비교 기준 없음' : below.startsWith('-') ? '하회' : above.startsWith('-') ? '상회' : '이내'
    return { id: month, name: formatMonthLong(month), values: [valueText, formatAmount(baseline), formatDelta(amountDifference(value, baseline)), range, status] }
  })
  return (
    <>
      <FactsTable title="우선 검토 조직·계정" headings={['조직 · 계정', '과거 차이 절댓값 합계', '차년도 제출 합계', '통계 기준선 합계', '기준선 대비']} rows={priorityRows} />
      <div className="agent-report-forecast">
        <h4>{first.org_name} · {first.account_name}</h4>
        {forecast.actual.length > 0 && <AnnualForecast data={forecast} readOnly />}
      </div>
      {historical.length > 0 && <FactsTable title="과거 확정 실적" headings={['기준월', '당시 계획', '확정 실적', '계획 대비']} rows={historical} />}
      <FactsTable title={`${data.plan_year}년 제출 계획`} headings={['기준월', '제출 계획', '통계 기준선', '기준선 대비', '참고 범위', '판정']} rows={planned} />
      {data.accounts.some(({ submitted_versions }) => submitted_versions.some(({ status }) => status === 'PENDING_REVIEW')) && <p>차년도 계획에 검토 중인 제출본이 포함되어 있습니다.</p>}
      {data.accounts.some(({ baseline }) => baseline?.is_synthetic_data) && <p>통계 기준선은 합성 데이터로 검증한 산식에 따른 참고값입니다.</p>}
      <p className="agent-report-source">자료 · 차년도 계획 제안</p>
    </>
  )
}
