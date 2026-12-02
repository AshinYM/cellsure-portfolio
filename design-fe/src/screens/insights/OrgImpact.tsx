import { useState } from 'react'
import { CURRENT, links, rows, type Row } from './monthlyData'
import { ALL, causeById, isBad, monthLabel, num, percent, rowsIn, signed, signedPercent, tone } from './monthlyModel'
import { Panel } from './ui'

const sorted = [...rows].sort((a, b) => a.impact - b.impact)
const maxImpact = Math.max(...rows.map(({ impact }) => Math.abs(impact)))

const changeWord = ({ kind, plan, actual }: Row) => {
  const raw = actual - plan
  if (kind === 'rev') return raw >= 0 ? '상회' : '미달'
  return raw > 0 ? '초과' : '절감'
}

function ImpactRow({ row, selected, dimmed, onPick }: { row: Row; selected: boolean; dimmed: boolean; onPick: () => void }) {
  const shade = tone(isBad(row.kind, row.plan, row.actual))
  const width = `${(Math.abs(row.impact) / maxImpact * 100).toFixed(1)}%`
  const className = [selected ? 'sel' : '', dimmed ? 'dim' : ''].join(' ').trim() || undefined
  return (
    <tr className={className} onClick={onPick}>
      <th scope="row">
        <button type="button" aria-pressed={selected} aria-label={`${row.org} ${row.account}`} onClick={event => { event.stopPropagation(); onPick() }}>
          <span className="monthly-org">{row.org}</span><span className="monthly-account">{row.account}</span>
        </button>
      </th>
      <td>{num(row.plan)}</td><td>{num(row.actual)}</td>
      <td className={shade}>{percent(row.actual / row.plan * 100)}</td>
      <td>{signed(row.actual - row.plan)}<span className={`monthly-word ${shade}`}>{changeWord(row)}</span></td>
      <td>
        <div className="monthly-impact" aria-hidden="true">
          {row.impact < 0 ? <><div className="neg" style={{ width }} /><div /></> : <><div /><div className="pos" style={{ width }} /></>}
        </div>
      </td>
      <td><span className={`monthly-impact-value ${tone(row.impact < 0)}`}>{signed(row.impact)}</span></td>
    </tr>
  )
}

function HowToRead() {
  const cost = sorted.find(({ kind, impact }) => kind === 'cost' && impact < 0)
  const revenue = sorted.find(({ kind }) => kind === 'rev')
  const total = rows.reduce((sum, { impact }) => sum + impact, 0)
  return (
    <div className="monthly-howto">
      <h4>읽는 법</h4>
      <ul>
        <li><b>영업이익 영향</b> = 이 조직·계정 때문에 {monthLabel(CURRENT)} 영업이익이 계획보다 줄어든(−) 또는 늘어난(+) 금액</li>
        {cost && <li>비용은 더 쓰면 영업이익이 줄어듭니다: {cost.account} {signed(cost.actual - cost.plan)} 초과 → 영업이익 영향 <span className="loss">{signed(cost.impact)}</span></li>}
        {revenue && <li>매출은 더 벌면 영업이익이 늘어납니다: {revenue.account} {signed(revenue.actual - revenue.plan)} → 영업이익 영향 <span className={tone(revenue.impact < 0)}>{signed(revenue.impact)}</span></li>}
        <li>모든 줄을 더하면 전사 영업이익의 계획 대비 차이(<span className={tone(total < 0)}>{signed(total)}</span>)와 같습니다</li>
      </ul>
    </div>
  )
}

function RowDetail({ row }: { row: Row }) {
  return (
    <section className="monthly-detail" aria-label="선택한 조직·계정 상세">
      <h3>{row.org} · {row.account}</h3>
      <dl className="monthly-metric">
        <dt>계정 실적</dt><dd>{num(row.actual)}</dd>
        <dt>계획 대비 증감</dt><dd>{signed(row.actual - row.plan)} ({signedPercent((row.actual / row.plan - 1) * 100)})</dd>
        <dt>영업이익 영향</dt><dd className={tone(row.impact < 0)}>{signed(row.impact)}</dd>
      </dl>
      <ul className="monthly-cause-list">
        {links.filter(link => link.row === row.id).map(link => {
          const cause = causeById.get(link.cause)
          return cause && (
            <li key={link.cause}>
              <span>{cause.label}<span className="monthly-tag">{cause.tag}</span> <span className="monthly-muted">· {cause.docs}</span></span>
              <b className={tone(link.value < 0)}>{signed(link.value)}</b>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function OrgImpact({ scope }: { scope: string }) {
  const [rowId, setRowId] = useState(() => scope === ALL ? 'm1' : rowsIn(scope)[0].id)
  const selected = rows.find(({ id }) => id === rowId) ?? sorted[0]
  const subtitle = <>계획보다 영업이익을 <b>줄인 곳(−)</b>과 <b>늘린 곳(+)</b>을 조직·계정별로 봅니다. 가장 많이 줄인 곳이 맨 위입니다.</>
  return (
    <Panel title={`${monthLabel(CURRENT)} 영업이익, 어느 조직·계정에서 줄고 늘었나`} subtitle={subtitle} unit="백만원">
      <div className="insights-card-body">
        <div className="insights-scroll">
          <table className="monthly-org-table">
            <colgroup><col /><col style={{ width: 96 }} /><col style={{ width: 96 }} /><col style={{ width: 120 }} /><col style={{ width: 140 }} /><col style={{ width: 240 }} /><col style={{ width: 84 }} /></colgroup>
            <thead><tr><th scope="col">조직 · 계정</th><th scope="col">계획</th><th scope="col">실적</th><th scope="col">달성률 · 집행률</th><th scope="col">계획 대비 증감</th><th scope="col" colSpan={2} className="center">영업이익 영향 (줄인 순)</th></tr></thead>
            <tbody>
              {sorted.map(row => <ImpactRow key={row.id} row={row} selected={row.id === selected.id} dimmed={scope !== ALL && row.org !== scope} onPick={() => setRowId(row.id)} />)}
            </tbody>
          </table>
        </div>
        <HowToRead />
        <RowDetail row={selected} />
      </div>
    </Panel>
  )
}
