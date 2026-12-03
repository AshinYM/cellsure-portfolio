import { useId } from 'react'
import { Link } from 'react-router'
import type { AggregateView } from '../api/endpoints'
import type { AggregateValue } from '../api/schema'
import { VALUE_TYPE } from '../domain/codes'
import { approvedMonthlyAmount } from '../domain/homeOverview'
import { amountDifference, decimalAmount, formatAmount, formatMonth, sumAmounts } from '../domain/format'

const UNMAPPED_ACCOUNT = '(조회 실패)'
const AMOUNT_COLUMNS = [
  { code: VALUE_TYPE.PLAN, label: '계획' },
  { code: VALUE_TYPE.ACTUAL, label: '실적' },
  { code: VALUE_TYPE.ESTIMATE, label: '승인 추정' },
]

/**
 * 집계 값에서 고를 수 있는 계정. 성격이 다른 계정(매출·비용)을 한 숫자로 더한 값은 뜻이 없어
 * 화면에서는 계정을 하나 골라 본다(집계 계정·손익 산식 TBD D-19).
 */
export function accountsOf(values: Array<{ account_key: string | null }>): string[] {
  return [...new Set(values.map((v) => v.account_key).filter((key): key is string => key != null))].sort()
}

/** 처음 보일 계정: 가장 많은 조직이 쓰는 계정. 조직별 값이 없으면 첫 계정이다. */
export function defaultAccount(aggregate: AggregateView): string {
  const accounts = accountsOf(aggregate.values)
  const ledgerCount = (account: string) => new Set(aggregate.organization_values?.filter((v) => v.account_key === account && (v.value_type ?? VALUE_TYPE.ESTIMATE) === VALUE_TYPE.ESTIMATE).map((v) => v.ledger_id)).size
  return accounts.reduce((best, account) => (ledgerCount(account) > ledgerCount(best) ? account : best), accounts[0] ?? '')
}

/** 금액은 서버가 승인 원장별로 제공한 같은 월·계정·값 유형 안에서만 합친다. */
export function scopeAggregate(aggregate: AggregateView, organizationId: string): AggregateView {
  if (!organizationId) return aggregate
  const used_versions = aggregate.used_versions.filter(({ ledger }) => ledger.organization_id === organizationId)
  const approved = new Set(used_versions.flatMap(({ ledger, version }) => version ? [ledger.ledger_id] : []))
  const organization_values = aggregate.organization_values?.filter((row) => approved.has(row.ledger_id))
  const values = new Map<string, AggregateValue>()
  for (const row of organization_values ?? []) {
    const amount = decimalAmount(row.approved_amount)
    if (amount == null) continue
    const period = formatMonth(row.period_month)
    const valueType = row.value_type ?? VALUE_TYPE.ESTIMATE
    const key = JSON.stringify([period, row.account_key, valueType])
    const previous = values.get(key)?.approved_amount
    const total = previous == null ? amount : sumAmounts([previous, amount])
    values.set(key, { period_month: period, account_key: row.account_key, value_type: valueType, approved_amount: total, adjustment_amount: null, total_amount: total })
  }
  return { ...aggregate, used_versions, organization_values, values: [...values.values()], adjustment_set: null }
}

/** 조직별 금액(API-AG-01 organization_values)은 원장 × 월 × 계정 × 값 유형 행이다. 화면은 집계와 같은 추정 값을 쓴다. */
export function orgEstimate(aggregate: AggregateView, ledgerId: string, month: string, account: string) {
  return aggregate.organization_values?.find((v) => v.ledger_id === ledgerId && formatMonth(v.period_month) === formatMonth(month) && (v.account_key ?? '') === account
    && (v.value_type ?? VALUE_TYPE.ESTIMATE) === VALUE_TYPE.ESTIMATE)?.approved_amount
}

export function monthsOf(values: Array<{ period_month: string }>): string[] {
  return [...new Set(values.map((v) => v.period_month))].sort()
}

/** 고른 계정에 승인분·조정·합계 중 하나라도 있는 달. 회차 범위 전체(앞뒤 빈 달 포함)를 다 늘어놓지 않으려고 쓴다. */
export function monthsWithAmounts(values: AggregateValue[], account: string): string[] {
  return monthsOf(values).filter((month) => {
    const value = pick(values, account, month)
    return value != null && (value.approved_amount != null || value.adjustment_amount != null || value.total_amount != null)
  })
}

/** 값 유형이 없는 이전 응답의 계정 금액은 추정이다. */
export function pick<T extends { period_month: string; account_key: string | null; value_type?: string | null }>(
  values: T[], account: string, month: string, type: string = VALUE_TYPE.ESTIMATE,
): T | undefined {
  return values.find((v) => formatMonth(v.period_month) === formatMonth(month) && (v.account_key ?? '') === account
    && (v.value_type === type || (v.value_type === undefined && type === VALUE_TYPE.ESTIMATE)))
}

export function adjustmentOf(values: AggregateValue[], month: string) {
  return values.find((value) => value.account_key == null && formatMonth(value.period_month) === formatMonth(month))?.adjustment_amount
}

const TOP_ACCOUNT_LIMIT = 5

function largestAccountGaps(amounts: AggregateValue[], month: string) {
  const gaps = accountsOf(amounts).flatMap((account) => {
    const amount = (type: string) => decimalAmount(pick(amounts, account, month, type)?.approved_amount)
    const actual = amount(VALUE_TYPE.ACTUAL)
    const gap = amountDifference(approvedMonthlyAmount(actual, amount(VALUE_TYPE.ESTIMATE)), amount(VALUE_TYPE.PLAN))
    return gap == null || account === UNMAPPED_ACCOUNT ? [] : [{ account, magnitude: gap.replace(/^-/, '') }]
  })
  return gaps.sort((a, b) => {
    const difference = amountDifference(b.magnitude, a.magnitude)
    if (difference === '0') return 0
    return difference?.startsWith('-') ? -1 : 1
  })
    .slice(0, TOP_ACCOUNT_LIMIT).map(({ account }) => account)
}

export function ApprovedAmounts({ values, month, title }: { values: AggregateValue[]; month: string; title: string }) {
  const headingId = useId()
  const amounts = values.filter((value) => formatMonth(value.period_month) === formatMonth(month))
  const accounts = largestAccountGaps(amounts, month)
  const columns = AMOUNT_COLUMNS.filter(({ code }) => amounts.some(({ value_type, approved_amount }) =>
    approved_amount != null && (value_type === code || (value_type === undefined && code === VALUE_TYPE.ESTIMATE))))
  const adjustment = adjustmentOf(amounts, month)
  const approved = (account: string, type: string) => formatAmount(pick(amounts, account, month, type)?.approved_amount)
  return (
    <section className="home-section" aria-labelledby={headingId}>
      <header className="home-section-head">
        <div><h2 id={headingId}>{title}</h2><p>계획 대비 차이 금액 상위 {TOP_ACCOUNT_LIMIT}개 · 천원</p></div>
        <Link className="btn" to="/aggregates">전사 집계 열기</Link>
      </header>
      {accounts.length === 0 ? <p className="amount-note">선택한 월에 계획과 비교할 승인 금액이 없습니다.</p> : (
        <div className="table-wrap amount-table" tabIndex={0} role="region" aria-label="계정별 추정 금액">
          <table className="data" aria-labelledby={headingId}>
            <thead><tr><th scope="col">계정</th>{columns.map(({ code, label }) => (
              <th key={code} scope="col" className={code === VALUE_TYPE.ESTIMATE ? 'num amount-focus' : 'num'}>{label}</th>
            ))}</tr></thead>
            <tbody key={month}>{accounts.map((account) => (
              <tr key={account}>
                <th scope="row">{account === UNMAPPED_ACCOUNT ? '미확정 계정' : account}</th>
                {columns.map(({ code }) => <td key={code} className={code === VALUE_TYPE.ESTIMATE ? 'num amount-focus' : 'num'}>{approved(account, code)}</td>)}
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {adjustment != null && <dl className="month-adjustment"><dt>전사 조정</dt><dd>{formatAmount(adjustment)} <small>천원</small></dd></dl>}
    </section>
  )
}

export function AccountSelect({ accounts, value, onChange, label = '계정' }: { accounts: string[]; value: string; onChange: (account: string) => void; label?: string }) {
  return (
    <label>{label}
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {accounts.map((account) => <option key={account}>{account}</option>)}
      </select>
    </label>
  )
}
