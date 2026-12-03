import { auditDifference, type AuditRow } from './auditModel'
import { Unit } from './ui'

export type QueueFilter = 'need' | 'ok' | 'all'

export const inFilter = (row: AuditRow, filter: QueueFilter) => filter === 'all' || (filter === 'ok' ? row.ok : !row.ok)

export function AuditQueue({ rows, filter, selected, onFilter, onSelect }: {
  rows: readonly AuditRow[]
  filter: QueueFilter
  selected: string | undefined
  onFilter: (filter: QueueFilter) => void
  onSelect: (id: string) => void
}) {
  const need = rows.filter(({ ok }) => !ok).length
  const options = [['need', '확인 필요', need], ['ok', '정상 일치', rows.length - need], ['all', '전체', rows.length]] as const
  const shown = rows.filter(row => inFilter(row, filter))
  return (
    <section className="insights-card audit-queue" aria-label="이번 회차 검토 대기열">
      <header className="insights-card-head">
        <h2>검토 대기열</h2>
        {shown.length > 0 && <Unit />}
      </header>
      <div className="audit-queue-controls">
        <div className="seg audit-queue-filters" role="group" aria-label="검증 결과">
          {options.map(([id, label, count]) => (
            <button key={id} type="button" aria-label={`${label} ${count}건`} aria-pressed={filter === id} onClick={() => onFilter(id)}>
              {label}<span className="count">{count}</span>
            </button>
          ))}
        </div>
      </div>
      {shown.length > 0 ? (
        <ul key={filter} className="audit-queue-list" aria-label="검토 항목" tabIndex={0}>
          {shown.map(row => {
            const difference = auditDifference(row)
            const result = row.badges[0] ?? (row.range ? '범위 일치' : '정상 일치')
            const extra = row.badges.length > 1 ? ` 외 ${row.badges.length - 1}건` : ''
            return (
              <li key={row.id}>
                <button type="button" className="audit-queue-row" aria-pressed={row.id === selected} onClick={() => onSelect(row.id)}
                  aria-label={`${row.org} · ${row.account}. ${result}${extra}. ${difference.label} ${difference.value}`}>
                  <span className="audit-queue-subject"><span>{row.org}</span><strong>{row.account}</strong></span>
                  <span className="audit-queue-amount"><span>{difference.label}</span><strong className={row.unexplained ? 'audit-attention' : undefined}>{difference.value}</strong></span>
                  <span className={row.ok ? 'audit-queue-result' : 'audit-queue-result audit-attention'}>
                    {result}{extra && <small>{extra}</small>}
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      ) : <p className="audit-queue-empty">이 조건에 해당하는 소명이 없습니다.</p>}
    </section>
  )
}
