import type { AggregateView } from '../api/endpoints'
import { useSession } from '../app/session'
import { VALUE_TYPE } from '../domain/codes'
import { decimalAmount, formatAmount, formatMonth, sumAmounts } from '../domain/format'

const TYPES = [
  { type: VALUE_TYPE.PLAN, label: '계획' },
  { type: VALUE_TYPE.ACTUAL, label: '실적' },
  { type: VALUE_TYPE.ESTIMATE, label: '승인 추정' },
] as const

export function OrganizationTotals({ aggregate, account, months, period }: {
  aggregate: AggregateView; account: string; months: string[]; period: string
}) {
  const { orgName } = useSession()
  const ledgerOrganizations = new Map(aggregate.used_versions.map(({ ledger }) => [ledger.ledger_id, ledger.organization_id]))
  const organizations = [...new Set(ledgerOrganizations.values())]
  const approvedLedgers = new Set(aggregate.used_versions.flatMap(({ ledger, version }) => version ? [ledger.ledger_id] : []))
  const includedMonths = new Set(months)
  const totals = new Map<string, string[]>()
  for (const value of aggregate.organization_values ?? []) {
    if (value.account_key !== account || !includedMonths.has(formatMonth(value.period_month)) || !approvedLedgers.has(value.ledger_id)) continue
    const amount = decimalAmount(value.approved_amount)
    if (amount == null) continue
    const key = `${ledgerOrganizations.get(value.ledger_id)}:${value.value_type ?? VALUE_TYPE.ESTIMATE}`
    const amounts = totals.get(key)
    if (amounts) amounts.push(amount)
    else totals.set(key, [amount])
  }
  const caption = `조직별 ${period}`
  return (
    <section className="section organization-totals" aria-label={caption}>
      <div className="aggregate-section-head"><h2>{caption}</h2><span className="muted">{account ? `${account} · ` : ''}단위: 천원</span></div>
      {aggregate.organization_values == null && <p className="hint muted">이 집계에는 조직별 금액이 제공되지 않습니다.</p>}
      {organizations.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label={`${caption} 표`}>
        <table className="data" aria-label={caption}>
          <thead><tr><th scope="col">조직</th>{TYPES.map(({ type, label }) => <th key={type} scope="col" className="num">{label}</th>)}</tr></thead>
          <tbody>{organizations.map((id) => <tr key={id}>
            <th scope="row">{orgName(id)}</th>
            {TYPES.map(({ type }) => {
              const amounts = totals.get(`${id}:${type}`)
              return <td key={type} className="num">{formatAmount(amounts ? sumAmounts(amounts) : null)}</td>
            })}
          </tr>)}</tbody>
        </table>
      </div> : <p className="muted">집계 대상 조직이 없습니다.</p>}
    </section>
  )
}
