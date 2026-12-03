import { useState } from 'react'
import { CURRENT, links, rows, type Row } from './monthlyData'
import { ALL, causeById, isBad, monthLabel, num, percent, orgsOfCause, scopeLabel, signed, signedPercent, tone } from './monthlyModel'
import { ImpactBar, Panel, Unit } from './ui'

const sorted = [...rows].sort((a, b) => a.impact - b.impact)
const maxImpact = Math.max(...rows.map(({ impact }) => Math.abs(impact)))

export function ImpactOverview({ scope }: { scope: string }) {
  const company = scope === ALL
  const visible = company ? rows : rows.filter(row => row.org === scope)
  const totals = new Map<string, number>()
  for (const row of visible) {
    const name = company ? row.org : row.account
    totals.set(name, (totals.get(name) ?? 0) + row.impact)
  }
  const ranked = [...totals].sort(([, a], [, b]) => Math.abs(b) - Math.abs(a))
  const maximum = Math.abs(ranked[0]?.[1] ?? 0)
  return (
    <section className="insights-card monthly-impact-overview" aria-labelledby="monthly-impact-heading">
      <header className="insights-card-head">
        <div>
          <h2 id="monthly-impact-heading">{company ? '조직별 영업이익 영향' : '계정별 영업이익 영향'}</h2>
          <p>{monthLabel(CURRENT)} 계획 대비{company ? '' : ` · ${scopeLabel(scope)}`}</p>
        </div>
        <Unit />
      </header>
      <div className="insights-card-body">
        <div className="monthly-impact-directions" aria-hidden="true"><span>이익 감소</span><span>이익 증가</span></div>
        <ul className="monthly-impact-list">
          {ranked.map(([name, impact]) => (
            <li key={name}>
              <div><span>{company ? scopeLabel(name) : name}</span><strong className={tone(impact < 0)}>{signed(impact)}</strong></div>
              <ImpactBar impact={impact} maximum={maximum} />
            </li>
          ))}
        </ul>
        <nav className="monthly-impact-links" aria-label="영업이익 영향 상세">
          <a href="#monthly-impact-detail">조직·계정 상세 보기</a>
          <a href="#monthly-cause-map">원인 경로 보기</a>
        </nav>
      </div>
    </section>
  )
}

const changeWord = ({ kind, plan, actual }: Row) => {
  const raw = actual - plan
  if (kind === 'rev') return raw >= 0 ? '상회' : '미달'
  return raw > 0 ? '초과' : '절감'
}

function ImpactRow({ row, selected, onPick }: { row: Row; selected: boolean; onPick: () => void }) {
  const shade = tone(isBad(row.kind, row.plan, row.actual))
  return (
    <tr className={selected ? 'sel' : undefined} onClick={onPick}>
      <th scope="row">
        <button type="button" aria-pressed={selected} aria-label={`${scopeLabel(row.org)} ${row.account}`} onClick={event => { event.stopPropagation(); onPick() }}>
          <span className="monthly-org">{scopeLabel(row.org)}</span><span className="monthly-account">{row.account}</span>
        </button>
      </th>
      <td>{num(row.plan)}</td><td>{num(row.actual)}</td>
      <td className={shade}>{percent(row.actual / row.plan * 100)}</td>
      <td>{signed(row.actual - row.plan)}<span className={`monthly-word ${shade}`}>{changeWord(row)}</span></td>
      <td><ImpactBar impact={row.impact} maximum={maxImpact} /></td>
      <td><span className={`monthly-impact-value ${tone(row.impact < 0)}`}>{signed(row.impact)}</span></td>
    </tr>
  )
}

function RowDetail({ row, scope }: { row: Row; scope: string }) {
  return (
    <section className="monthly-detail" aria-label="선택한 조직·계정 상세">
      <h3>{scopeLabel(row.org)} · {row.account}</h3>
      <dl className="monthly-metric">
        <dt>계정 실적</dt><dd>{num(row.actual)}</dd>
        <dt>계획 대비 증감</dt><dd>{signed(row.actual - row.plan)} ({signedPercent((row.actual / row.plan - 1) * 100)})</dd>
        <dt>영업이익 영향</dt><dd className={tone(row.impact < 0)}>{signed(row.impact)}</dd>
      </dl>
      <ul className="monthly-cause-list">
        {links.filter(link => link.row === row.id).map(link => {
          const cause = causeById.get(link.cause)
          const docs = cause && cause.docs !== '—' && (scope === ALL || orgsOfCause(cause.id).size === 1) ? cause.docs : null
          return cause && (
            <li key={link.cause}>
              <span>{cause.label}<span className="monthly-tag">{cause.tag}</span> {docs && <span className="monthly-muted">· {docs}</span>}</span>
              <b className={tone(link.value < 0)}>{signed(link.value)}</b>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function OrgImpact({ scope }: { scope: string }) {
  const [rowId, setRowId] = useState('m1')
  const visible = scope === ALL ? sorted : sorted.filter(row => row.org === scope)
  const selected = visible.find(({ id }) => id === rowId) ?? visible[0]
  const total = visible.reduce((sum, { impact }) => sum + impact, 0)
  return (
    <Panel title={`${monthLabel(CURRENT)} 조직·계정별 영업이익 영향`} subtitle="계획 대비 · 이익 감소가 큰 순" unit>
      <div className="insights-card-body">
        <div className="insights-scroll">
          <table className="monthly-org-table">
            <colgroup><col /><col style={{ width: 106 }} /><col style={{ width: 106 }} /><col style={{ width: 120 }} /><col style={{ width: 145 }} /><col style={{ width: 190 }} /><col style={{ width: 111 }} /></colgroup>
            <thead><tr><th scope="col">조직 · 계정</th><th scope="col">계획</th><th scope="col">실적</th><th scope="col">달성률 · 집행률</th><th scope="col">계획 대비 증감</th><th scope="col" colSpan={2} className="center">영업이익 영향</th></tr></thead>
            <tbody>
              {visible.map(row => <ImpactRow key={row.id} row={row} selected={row.id === selected?.id} onPick={() => setRowId(row.id)} />)}
            </tbody>
            <tfoot><tr><th scope="row" colSpan={6}>{scopeLabel(scope)} 영업이익 영향 합계</th><td className={tone(total < 0)}>{signed(total)}</td></tr></tfoot>
          </table>
        </div>
        {selected && <RowDetail row={selected} scope={scope} />}
      </div>
    </Panel>
  )
}
