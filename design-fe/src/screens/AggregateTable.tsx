import { Fragment, useId, useState, type ReactNode } from 'react'
import { Link } from 'react-router'
import type { AggregateView } from '../api/endpoints'
import type { Submission } from '../api/schema'
import { VALUE_TYPE } from '../domain/codes'
import { decimalAmount, formatAmount, formatDateTime, formatMonth, sumAmounts } from '../domain/format'
import { adjustmentOf, pick } from './aggregateShared'
import { OrganizationTotals } from './OrganizationTotals'

type Used = AggregateView['used_versions'][number]
export type PeriodLine = { label: string; amounts: Array<string | null> }
export type PeriodLabel = '누계' | '연간 합계'

const VALUE_TYPES = [
  { type: VALUE_TYPE.PLAN, label: '계획' },
  { type: VALUE_TYPE.ACTUAL, label: '실적' },
  { type: VALUE_TYPE.ESTIMATE, label: '추정' },
] as const

export function usedNote(used: Used, submissions: Submission[]): string {
  if (!used.version) return '승인본 없음 — 집계에 넣지 않음'
  const latest = submissions.find((s) => s.ledger.ledger_id === used.ledger.ledger_id)?.versions.at(-1)
  if (latest && latest.document_version_id !== used.version.document_version_id) return '새 제출 미승인 — 직전 승인값 사용'
  return latest && used.version.cycle_target_id != null ? '이번 회차 승인' : ''
}

export const monthsThrough = (year: number | string, month: number): string[] =>
  Array.from({ length: month }, (_, index) => `${year}-${String(index + 1).padStart(2, '0')}`)

export function periodLine(label: string, months: string[], amountOf: (month: string) => string | null | undefined): PeriodLine {
  return { label, amounts: months.map((month) => decimalAmount(amountOf(month))) }
}

function lineTotal(amounts: PeriodLine['amounts']) {
  const present = amounts.filter((value): value is string => value !== null)
  return { amount: present.length ? sumAmounts(present) : null, count: present.length }
}

export function PeriodSummary({ label, lines, months }: { label: string; lines: PeriodLine[]; months: string[] }) {
  return (
    <div className="table-wrap aggregate-period-summary">
      <table className="data" aria-label={label}>
        <thead><tr><th scope="col">구분</th><th scope="col" className="num">금액</th><th scope="col" className="num">금액이 있는 월</th></tr></thead>
        <tbody>{lines.map(({ label: name, amounts }) => {
          const { amount, count } = lineTotal(amounts)
          return <tr key={name}><th scope="row">{name}</th><td className="num">{formatAmount(amount)}</td><td className="num muted">{count} / {months.length}개월</td></tr>
        })}</tbody>
      </table>
    </div>
  )
}

export function MonthlyAmounts({ label, lines, months, showYear = false }: { label: string; lines: PeriodLine[]; months: string[]; showYear?: boolean }) {
  return (
    <div className="table-wrap aggregate-monthly-table" tabIndex={0} role="region" aria-label={label}>
      <table className="data" aria-label={label}>
        <thead><tr><th scope="col">월</th>{lines.map((line) => <th key={line.label} scope="col" className="num">{line.label}</th>)}</tr></thead>
        <tbody>{months.map((month, index) => (
          <tr key={month}>
            <th scope="row">{showYear ? formatMonth(month) : `${Number(month.slice(5, 7))}월`}</th>
            {lines.map((line) => <td key={line.label} className="num">{formatAmount(line.amounts[index])}</td>)}
          </tr>
        ))}</tbody>
      </table>
    </div>
  )
}

export function MonthlyDetail({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const id = useId()
  return (
    <div className="aggregate-monthly-detail">
      <button type="button" className="btn" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>{label}</button>
      <div id={id} hidden={!open}>{open && children}</div>
    </div>
  )
}

function LedgerTotals({ aggregate, submissions, account, months, period, metrics }: {
  aggregate: AggregateView; submissions: Submission[]; account: string; months: string[]; period: PeriodLabel; metrics: Array<(typeof VALUE_TYPES)[number]>
}) {
  const [expanded, setExpanded] = useState<string | null>(null)
  const detailsId = useId()
  const byLedger = new Map<string, NonNullable<AggregateView['organization_values']>>()
  for (const value of aggregate.organization_values ?? []) {
    const rows = byLedger.get(value.ledger_id)
    if (rows) rows.push(value)
    else byLedger.set(value.ledger_id, [value])
  }
  return (
    <div className="table-wrap aggregate-ledger-table" tabIndex={0} role="region" aria-label={`원장별 ${period}`}>
      <table className="data" aria-label={`원장별 ${period}`}>
        <thead><tr><th scope="col">원장</th><th scope="col">반영 근거</th>{metrics.map(({ type, label }) => <th key={type} scope="col" className="num">{label}</th>)}<th scope="col">상세</th></tr></thead>
        <tbody>{aggregate.used_versions.map((used) => {
          const { ledger_id: id, ledger_name: name } = used.ledger
          const values = used.version ? (byLedger.get(id) ?? []) : []
          const lines = metrics.map(({ type, label }) => periodLine(label, months, (month) => pick(values, account, month, type)?.approved_amount))
          const hasDetails = lines.some(({ amounts }) => amounts.some((amount) => amount !== null))
          const opened = hasDetails && expanded === id
          const note = usedNote(used, submissions)
          return (
            <Fragment key={id}>
              <tr>
                <th scope="row"><Link to={`/ledgers/${encodeURIComponent(id)}`}>{name}</Link></th>
                <td className="aggregate-ledger-source">
                  {used.version && <span>v{used.version.document_version_version_no}{used.review_event && ` · ${formatDateTime(used.review_event.review_event_acted_at)} 승인`}</span>}
                  {note && <small className="muted">{note}</small>}
                </td>
                {lines.map(({ label, amounts }) => {
                  const { amount, count } = lineTotal(amounts)
                  return <td key={label} className="num">{formatAmount(amount)}{count > 0 && count < months.length && <small className="muted">{count} / {months.length}개월</small>}</td>
                })}
                <td>{hasDetails && (
                  <button type="button" className="btn" aria-label={`${name} 월별 상세`} aria-expanded={opened} aria-controls={opened ? detailsId : undefined} onClick={() => setExpanded(opened ? null : id)}>월별 상세</button>
                )}</td>
              </tr>
              {opened && <tr className="aggregate-ledger-detail"><td id={detailsId} colSpan={metrics.length + 3}><MonthlyAmounts label={`${name} 월별 금액`} months={months} lines={lines} /></td></tr>}
            </Fragment>
          )
        })}</tbody>
      </table>
    </div>
  )
}

/** 기간과 계정이 같아도 값 유형별로 집계한다. 전사 조정은 계정·원장별 금액과 별도로 본다. */
export function AggregateTable({ aggregate, submissions, account, months, period, composition }: {
  aggregate: AggregateView; submissions: Submission[]; account: string; months: string[]; period: PeriodLabel; composition?: ReactNode
}) {
  const { values } = aggregate
  const typed = values.some(({ value_type }) => value_type !== undefined)
  const metrics = VALUE_TYPES.filter(({ type }) => type === VALUE_TYPE.ESTIMATE || values.some((v) =>
    v.account_key === account && v.value_type === type && v.approved_amount != null && formatMonth(v.period_month).slice(0, 4) === months[0]?.slice(0, 4)))
  const lines = [
    ...metrics.map(({ type, label }) => periodLine(typed ? `계정별 승인 ${label}` : '조직 승인분 합계', months, (month) => pick(values, account, month, type)?.approved_amount)),
    periodLine('전사 조정', months, (month) => typed ? adjustmentOf(values, month) : pick(values, account, month)?.adjustment_amount),
    ...(!typed ? [periodLine('조정 후 전사 추정', months, (month) => pick(values, account, month)?.total_amount)] : []),
  ]
  return (
    <>
      <OrganizationTotals aggregate={aggregate} account={account} months={months} period={period} />
      <section className="section aggregate-period">
        <div className="aggregate-section-head">
          <h2>전사 {period}</h2>
          <span className="muted">단위: 천원</span>
        </div>
        <PeriodSummary label={`전사 ${period}`} months={months} lines={lines} />
        <p className="hint muted">금액이 있는 월만 합산했습니다. 월별 상세의 ‘—’는 해당 값이 없음을 뜻합니다.</p>
        <MonthlyDetail label="전사 월별 상세">
          <MonthlyAmounts label="전사 월별 금액" months={months} lines={lines} />
          {composition}
        </MonthlyDetail>
      </section>
      <section className="section">
        <div className="aggregate-section-head">
          <h2>원장별 {period}</h2>
          <span className="muted">단위: 천원</span>
        </div>
        {!aggregate.organization_values && <p className="hint muted">원장별 금액 상세는 제공되지 않습니다.</p>}
        {aggregate.used_versions.length > 0 ? <LedgerTotals aggregate={aggregate} submissions={submissions} account={account} months={months} period={period} metrics={metrics} /> : <p className="muted">집계 대상 원장이 없습니다.</p>}
      </section>
    </>
  )
}
