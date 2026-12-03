import { STATUS_LABEL, millions, type AuditRow } from './auditModel'

export type QueueFilter = 'need' | 'ok' | 'all'

export const inFilter = (row: AuditRow, filter: QueueFilter) => filter === 'all' || (filter === 'ok' ? row.ok : !row.ok)

const statusClass = { APPROVED: '', UNAPPROVED: 'un', REJECTED: 'rej' } as const

function Coverage({ row }: { row: AuditRow }) {
  if (row.coverage === null) return <span className="audit-none">—</span>
  const over = row.coverage > 100
  return (
    <div className="audit-cov">
      <div className={over ? 'audit-cov-bar over' : 'audit-cov-bar'} aria-hidden="true"><i style={{ width: `${Math.min(100, Math.max(0, row.coverage))}%` }} /></div>
      <b className={over ? 'loss' : undefined}>{row.coverage.toFixed(1)}%</b>
    </div>
  )
}

function unexplainedText(row: AuditRow) {
  if (row.unexplained === 0) return '0'
  return row.recon === 'OVER_EXPLAINED' ? `${millions(row.unexplained, false)} 초과` : millions(row.unexplained)
}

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
    <section className="insights-card" aria-label="이번 회차 검토 대기열">
      <header className="insights-card-head">
        <div><h2>이번 회차 검토 대기열 <span className="audit-sub">· 미확인 금액이 큰 순</span></h2><p>줄을 누르면 아래에 갭 구성과 보완 질문이 나옵니다.</p></div>
        <div className="audit-head-tools">
          <div className="seg" role="group" aria-label="보기">
            {options.map(([id, label, count]) => (
              <button key={id} type="button" aria-pressed={filter === id} onClick={() => onFilter(id)}>{label}<span className="count">{count}</span></button>
            ))}
          </div>
          <span className="insights-unit">단위: 백만원</span>
        </div>
      </header>
      <div className="insights-card-body audit-queue-body">
        <div className="insights-scroll">
          <table className="audit-queue">
            <thead><tr><th scope="col">조직 · 계정</th><th scope="col">상태</th><th scope="col" className="r">원장 갭</th><th scope="col" className="r">미확인 금액</th><th scope="col">확인 비율</th><th scope="col">확인 필요</th></tr></thead>
            <tbody>
              {shown.map(row => (
                <tr key={row.id} className={row.id === selected ? 'sel' : undefined} onClick={() => onSelect(row.id)}>
                  <th scope="row"><button type="button" aria-pressed={row.id === selected} onClick={event => { event.stopPropagation(); onSelect(row.id) }}>{row.org} · {row.account}</button></th>
                  <td><span className={`audit-status ${statusClass[row.status]}`}>{STATUS_LABEL[row.status]}</span></td>
                  <td className={`r ${row.gap < 0 ? 'loss' : 'gain'}`}>{millions(row.gap)}</td>
                  <td className={row.unexplained ? 'r loss' : 'r'}>{unexplainedText(row)}</td>
                  <td><Coverage row={row} /></td>
                  <td className="wrap">{row.ok ? <span className="audit-none">없음</span> : row.badges.map(badge => <span key={badge} className="audit-badge">{badge}</span>)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {shown.length === 0 && <p className="audit-empty">이 보기에 해당하는 소명이 없습니다.</p>}
        <p className="audit-legend-note">[미승인]·[반려]·승인은 <b>상태</b>(소명 승인 상태 3종)이고, 오른쪽 배지는 AI <b>판정</b>입니다. 두 가지를 섞지 않습니다. 승인·반려는 사람이 정합니다. <b>확인 비율</b> = 소명에 적힌 금액 합계 ÷ 원장 갭. 진한 부분이 소명으로 확인된 금액, 연한 부분이 아직 설명되지 않은 금액입니다.</p>
      </div>
    </section>
  )
}
