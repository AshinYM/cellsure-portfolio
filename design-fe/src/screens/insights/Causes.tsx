import { useState, type KeyboardEvent } from 'react'
import { causes, links, rows, type Cause, type Link } from './monthlyData'
import { ALL, causeById, causeTotals, orgsOfCause, rowById, scopeLabel, signed, tone } from './monthlyModel'
import { ChoiceGroup, Panel } from './ui'

const filters = [
  { id: 'all', label: '전체' },
  { id: 'multi', label: '여러 조직에 걸친 원인' },
  { id: 'single', label: '한 조직 원인' },
] as const
type Filter = (typeof filters)[number]['id']

const NODE_W = 250, NODE_H = 46, GAP = 12, TOP = 34
const COLUMNS = [10, 325, 640] as const
const sum = (values: Record<string, number>) => Object.values(values).reduce((total, value) => total + value, 0)
const maxValue = Math.max(...links.map(({ value }) => Math.abs(value)), ...rows.map(({ impact }) => Math.abs(impact)))
const strokeOf = (value: number) => Math.max(2, Math.abs(value) / maxValue * 16)
const rowAt = (index: number) => TOP + index * (NODE_H + GAP)
const middle = (index: number) => rowAt(index) + NODE_H / 2
const curve = (x1: number, y1: number, x2: number, y2: number) => `M${x1} ${y1} C${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`

function keep(cause: Cause, filter: Filter) {
  if (filter === 'all') return true
  const spread = orgsOfCause(cause.id).size
  return filter === 'multi' ? spread > 1 : spread === 1
}

function Node({ x, index, title, value, on, onPick }: {
  x: number; index: number; title: string; value: number; on: boolean; onPick?: () => void
}) {
  const className = ['monthly-node', value < 0 ? 'neg' : 'pos', on ? 'on' : '', onPick ? 'click' : ''].filter(Boolean).join(' ')
  const keyDown = (event: KeyboardEvent) => {
    if (event.key !== 'Enter' && event.key !== ' ') return
    event.preventDefault()
    onPick?.()
  }
  const interactive = onPick ? { role: 'button', tabIndex: 0, 'aria-pressed': on, 'aria-label': `${title} ${signed(value)}`, onClick: onPick, onKeyDown: keyDown } : {}
  return (
    <g className={className} transform={`translate(${x},${rowAt(index)})`} {...interactive}>
      <rect className="box" width={NODE_W} height={NODE_H} rx="6" />
      <rect className="accent" width="4" height={NODE_H} rx="2" />
      <text className="title" x="14" y="19">{title}</text>
      <text x="14" y="37" className={value < 0 ? 'label-loss' : 'label-gain'}>{signed(value)}</text>
    </g>
  )
}

type CauseTotals = ReturnType<typeof causeTotals>

function Flow({ shown, visibleLinks, totals, selected, onPick }: {
  shown: readonly Cause[]
  visibleLinks: readonly Link[]
  totals: CauseTotals
  selected: string
  onPick: (id: string) => void
}) {
  const orgs = Object.keys(totals.byOrg)
  const accounts = Object.keys(totals.byAccount)
  const visibleRows = rows.filter(({ id }) => Object.hasOwn(totals.byRow, id))
  const height = TOP + Math.max(shown.length, orgs.length, accounts.length) * (NODE_H + GAP) + 6
  const causeY = new Map(shown.map((cause, index) => [cause.id, middle(index)]))
  const orgY = new Map(orgs.map((org, index) => [org, middle(index)]))
  const accountY = new Map(accounts.map((account, index) => [account, middle(index)]))
  const selectedTotals = causeTotals(visibleLinks.filter(({ cause }) => cause === selected))
  const selectedRowList = visibleRows.filter(({ id }) => Object.hasOwn(selectedTotals.byRow, id))
  return (
    <svg className="monthly-plot monthly-flow" viewBox={`0 0 900 ${height}`} role="group" aria-label="원인 · 조직 · 계정 연결">
      <text x={COLUMNS[0] + 2} y="18" className="column-head">원인 (소명서)</text>
      <text x={COLUMNS[1] + 2} y="18" className="column-head">조직</text>
      <text x={COLUMNS[2] + 2} y="18" className="column-head">계정</text>
      {visibleLinks.map(link => {
        const from = causeY.get(link.cause)
        const row = rowById.get(link.row)
        if (from === undefined || !row) return null
        return <path key={`${link.cause}-${link.row}`} className={`monthly-link ${link.value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[0] + NODE_W, from, COLUMNS[1], orgY.get(row.org) ?? 0)} strokeWidth={strokeOf(link.value)} strokeOpacity={link.cause === selected ? 0.85 : 0.14} />
      })}
      {visibleRows.map(row => {
        const on = Object.hasOwn(selectedTotals.byRow, row.id)
        const value = on ? selectedTotals.byRow[row.id] : totals.byRow[row.id]
        const [y1, y2] = [orgY.get(row.org) ?? 0, accountY.get(row.account) ?? 0]
        return (
          <g key={row.id}>
            <path className={`monthly-link ${value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[1] + NODE_W, y1, COLUMNS[2], y2)} strokeWidth={strokeOf(value)} strokeOpacity={on ? 0.85 : 0.14} />
            {on && <text x={(COLUMNS[1] + NODE_W + COLUMNS[2]) / 2} y={(y1 + y2) / 2 - 6} textAnchor="middle" className={value < 0 ? 'label-loss' : 'label-gain'}>{signed(value)}</text>}
          </g>
        )
      })}
      {shown.map((cause, index) => <Node key={cause.id} x={COLUMNS[0]} index={index} title={cause.label} value={totals.byCause[cause.id] ?? 0} on={cause.id === selected} onPick={() => onPick(cause.id)} />)}
      {orgs.map((org, index) => <Node key={org} x={COLUMNS[1]} index={index} title={scopeLabel(org)} value={totals.byOrg[org] ?? 0} on={selectedRowList.some(row => row.org === org)} />)}
      {accounts.map((account, index) => <Node key={account} x={COLUMNS[2]} index={index} title={account} value={totals.byAccount[account] ?? 0} on={selectedRowList.some(row => row.account === account)} />)}
    </svg>
  )
}

function CauseDetail({ causeId, scope, visibleLinks, totals }: {
  causeId: string; scope: string; visibleLinks: readonly Link[]; totals: CauseTotals
}) {
  const cause = causeById.get(causeId)
  if (!cause) return null
  const total = totals.byCause[cause.id] ?? 0
  const showExplanation = scope === ALL || orgsOfCause(causeId).size === 1
  return (
    <section className="monthly-detail" aria-label="선택한 원인 상세">
      <h3>{cause.label}<span className="monthly-tag">{cause.tag}</span> <span className={tone(total < 0)}>{signed(total)}</span></h3>
      {showExplanation && <p>{cause.detail}</p>}
      <ul className="monthly-cause-list">
        {visibleLinks.filter(link => link.cause === cause.id).map(link => {
          const row = rowById.get(link.row)
          return row && <li key={link.row}><span>{scopeLabel(row.org)} · {row.account}</span><b className={tone(link.value < 0)}>{signed(link.value)}</b></li>
        })}
      </ul>
      {showExplanation && cause.docs !== '—' && <p className="monthly-foot">근거 소명 {cause.docs}</p>}
    </section>
  )
}

export function Causes({ scope }: { scope: string }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [picked, setPicked] = useState('c1')
  const matchingCauses = new Set(causes.filter(cause => keep(cause, filter)).map(({ id }) => id))
  const visibleLinks = links.filter(({ cause, row }) => matchingCauses.has(cause) && (scope === ALL || rowById.get(row)?.org === scope))
  const totals = causeTotals(visibleLinks)
  const shown = causes.filter(({ id }) => Object.hasOwn(totals.byCause, id))
  const selected = shown.some(({ id }) => id === picked) ? picked : shown[0]?.id
  const subtitle = <>소명에 연결된 원인, 조직, 계정을 영업이익 영향 기준으로 봅니다. {selected && <span className="monthly-check">{scopeLabel(scope)} · 표시된 원인 합계 {signed(sum(totals.byCause))}</span>}</>
  return (
    <Panel title="원인별 영향 경로 — 무엇이 어느 조직의 어떤 계정을 움직였나" subtitle={subtitle} unit={Boolean(selected)}>
      <div className="insights-card-body">
        <div className="monthly-controls">
          <ChoiceGroup label="원인 범위" options={filters} selected={filter} onChange={setFilter} />
          <div className="monthly-legend"><span><i className="box gain" />이익 증가</span><span><i className="box loss" />이익 감소</span><span>선 굵기 = 금액</span></div>
        </div>
        {selected ? <>
          <div className="insights-scroll"><Flow shown={shown} visibleLinks={visibleLinks} totals={totals} selected={selected} onPick={setPicked} /></div>
          <CauseDetail causeId={selected} scope={scope} visibleLinks={visibleLinks} totals={totals} />
        </> : <div className="monthly-detail"><p>이 범위에 연결된 원인이 없습니다.</p></div>}
      </div>
    </Panel>
  )
}
