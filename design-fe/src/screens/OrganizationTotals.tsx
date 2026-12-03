import { Link } from 'react-router'
import type { AggregateView } from '../api/endpoints'
import { useSession } from '../app/session'
import { TableCard } from '../components/cards'
import { Status, TermTooltip } from '../components/ui'
import { isInQueue, isReasonPending, type Row } from '../domain/submissions'
import { VALUE_TYPE } from '../domain/codes'
import { decimalAmount, formatAmount, formatMonth, formatMonthLong, sumAmounts } from '../domain/format'

const TYPES = [
  { type: VALUE_TYPE.PLAN, label: '계획' },
  { type: VALUE_TYPE.ACTUAL, label: '실적' },
  { type: VALUE_TYPE.ESTIMATE, label: '승인 추정' },
] as const

function CycleStatus({ row }: { row: Row }) {
  const text = isReasonPending(row) ? '소명 대기' : isInQueue(row) ? '검토 중' : undefined
  const { ledger } = row.submission
  return <Link className="home-cycle-status" aria-label={`${ledger.ledger_name} · ${text ?? row.status}`}
    to={row.latest ? `/versions/${row.latest.document_version_id}/gaps` : `/submissions?org=${encodeURIComponent(ledger.organization_id)}&status=미제출`}>
    {text ? <span className="status" data-tone="pending">{text}</span>
      : <Status status={row.latest?.document_version_workflow_status} hasVersion={!!row.latest} />}
  </Link>
}

const HOME_COLUMNS = [
  { type: VALUE_TYPE.PLAN, label: '누적 계획', description: '1월부터 기준월까지의 계획 합계' },
  { type: VALUE_TYPE.ACTUAL, label: '누적 실적', description: '1월부터 기준월까지 조회된 실적 합계' },
  { type: VALUE_TYPE.ESTIMATE, label: '누적 승인 추정', description: '1월부터 기준월까지 승인본에 포함된 추정분 합계' },
] as const

export function OrganizationTotals({ aggregate, account, months, period, showCycleStatus, cycleRows }: {
  aggregate: AggregateView; account: string; months: string[]; period: string; showCycleStatus?: boolean; cycleRows?: Row[]
}) {
  const { orgName } = useSession()
  const ledgerOrganizations = new Map(aggregate.used_versions.map(({ ledger }) => [ledger.ledger_id, ledger.organization_id]))
  const organizations = [...new Set([...ledgerOrganizations.values(), ...(cycleRows ?? []).map((row) => row.submission.ledger.organization_id)])]
  const columns = showCycleStatus ? HOME_COLUMNS : TYPES
  const approvedLedgers = new Set(aggregate.used_versions.flatMap(({ ledger, version }) => version ? [ledger.ledger_id] : []))
  const includedMonths = new Set(months)
  const totals = new Map<string, string[]>()
  const latestActual = new Map<string, string>()
  const year = months[0]?.slice(0, 4)
  for (const value of aggregate.organization_values ?? []) {
    if (!approvedLedgers.has(value.ledger_id)) continue
    const month = formatMonth(value.period_month)
    const amount = decimalAmount(value.approved_amount)
    if (amount == null) continue
    const id = ledgerOrganizations.get(value.ledger_id)!
    if (showCycleStatus && value.value_type === VALUE_TYPE.ACTUAL && month.slice(0, 4) === year && month > (latestActual.get(id) ?? '')) {
      latestActual.set(id, month)
    }
    if (value.account_key !== account || !includedMonths.has(month)) continue
    const key = `${id}:${value.value_type ?? VALUE_TYPE.ESTIMATE}`
    const amounts = totals.get(key)
    if (amounts) amounts.push(amount)
    else totals.set(key, [amount])
  }
  const caption = `조직별 ${period}`
  return (
    <TableCard title={caption} caption={[account, showCycleStatus && `1월~${Number(months.at(-1)?.slice(5))}월`, '단위: 천원'].filter(Boolean).join(' · ')} className="organization-totals">
      {aggregate.organization_values == null && <p className="hint muted">이 집계에는 조직별 금액이 제공되지 않습니다.</p>}
      {organizations.length ? <div className="table-wrap" tabIndex={0} role="region" aria-label={`${caption} 표`}>
        <table className="data" aria-label={caption}>
          <thead><tr><th scope="col">조직</th>{columns.map((column) => <th key={column.type} scope="col" className="num">{'description' in column ? <TermTooltip term={column.label} description={column.description} showLabel /> : column.label}</th>)}{showCycleStatus && <><th scope="col">최근 실적 월</th><th scope="col">회차 상태</th></>}</tr></thead>
          <tbody>{organizations.map((id) => <tr key={id}>
            <th scope="row">{orgName(id)}</th>
            {columns.map(({ type }) => {
              const amounts = totals.get(`${id}:${type}`)
              return <td key={type} className="num">{formatAmount(amounts ? sumAmounts(amounts) : null)}</td>
            })}
            {showCycleStatus && <td>{latestActual.has(id) ? formatMonthLong(latestActual.get(id)) : '—'}</td>}
            {showCycleStatus && <td>{(cycleRows ?? []).filter((row) => row.submission.ledger.organization_id === id)
              .map((row) => <CycleStatus key={row.submission.target.cycle_target_id} row={row} />)}</td>}
          </tr>)}</tbody>
        </table>
      </div> : <p className="muted">집계 대상 조직이 없습니다.</p>}
    </TableCard>
  )
}
