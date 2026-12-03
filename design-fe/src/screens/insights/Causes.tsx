import { useState, type KeyboardEvent } from 'react'
import { causes, links, rows, type Cause } from './monthlyData'
import { ALL, causeById, causeTotals, orgsOfCause, rowById, signed, tone } from './monthlyModel'
import { ChoiceGroup, Panel } from './ui'

const filters = [
  { id: 'all', label: '전체' },
  { id: 'multi', label: '여러 조직에 걸친 원인' },
  { id: 'single', label: '한 조직 원인' },
] as const
type Filter = (typeof filters)[number]['id']

const NODE_W = 250, NODE_H = 46, GAP = 12, TOP = 34
const COLUMNS = [10, 325, 640] as const
const orgs = [...new Set(rows.map(({ org }) => org))]
const accounts = [...new Set(rows.map(({ account }) => account))]
const totals = causeTotals()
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

function Node({ x, index, title, value, on, faded, onPick }: {
  x: number; index: number; title: string; value: number; on: boolean; faded?: boolean; onPick?: () => void
}) {
  const className = ['monthly-node', value < 0 ? 'neg' : 'pos', on ? 'on' : '', faded ? 'faded' : '', onPick ? 'click' : ''].filter(Boolean).join(' ')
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

function Flow({ shown, selected, scope, onPick }: { shown: readonly Cause[]; selected: string | undefined; scope: string; onPick: (id: string) => void }) {
  const height = TOP + Math.max(shown.length, orgs.length, accounts.length) * (NODE_H + GAP) + 6
  const causeY = new Map(shown.map((cause, index) => [cause.id, middle(index)]))
  const orgY = new Map(orgs.map((org, index) => [org, middle(index)]))
  const accountY = new Map(accounts.map((account, index) => [account, middle(index)]))
  const selectedRows = new Set(links.filter(({ cause }) => cause === selected).map(({ row }) => row))
  const selectedRowList = rows.filter(({ id }) => selectedRows.has(id))
  return (
    <svg className="monthly-plot monthly-flow" viewBox={`0 0 900 ${height}`} role="group" aria-label="원인 · 조직 · 계정 연결">
      <text x={COLUMNS[0] + 2} y="18" className="column-head">원인 (소명서)</text>
      <text x={COLUMNS[1] + 2} y="18" className="column-head">조직</text>
      <text x={COLUMNS[2] + 2} y="18" className="column-head">계정</text>
      {links.map(link => {
        const from = causeY.get(link.cause)
        const row = rowById.get(link.row)
        if (from === undefined || !row) return null
        return <path key={`${link.cause}-${link.row}`} className={`monthly-link ${link.value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[0] + NODE_W, from, COLUMNS[1], orgY.get(row.org) ?? 0)} strokeWidth={strokeOf(link.value)} strokeOpacity={link.cause === selected ? 0.85 : 0.14} />
      })}
      {rows.map(row => {
        const on = selectedRows.has(row.id)
        const value = on ? links.filter(link => link.cause === selected && link.row === row.id).reduce((total, link) => total + link.value, 0) : row.impact
        const [y1, y2] = [orgY.get(row.org) ?? 0, accountY.get(row.account) ?? 0]
        return (
          <g key={row.id}>
            <path className={`monthly-link ${value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[1] + NODE_W, y1, COLUMNS[2], y2)} strokeWidth={strokeOf(value)} strokeOpacity={on ? 0.85 : 0.14} />
            {on && <text x={(COLUMNS[1] + NODE_W + COLUMNS[2]) / 2} y={(y1 + y2) / 2 - 6} textAnchor="middle" className={value < 0 ? 'label-loss' : 'label-gain'}>{signed(value)}</text>}
          </g>
        )
      })}
      {shown.map((cause, index) => <Node key={cause.id} x={COLUMNS[0]} index={index} title={cause.label} value={totals.byCause[cause.id] ?? 0} on={cause.id === selected} onPick={() => onPick(cause.id)} />)}
      {orgs.map((org, index) => <Node key={org} x={COLUMNS[1]} index={index} title={org} value={totals.byOrg[org] ?? 0} on={selectedRowList.some(row => row.org === org)} faded={scope !== ALL && org !== scope} />)}
      {accounts.map((account, index) => <Node key={account} x={COLUMNS[2]} index={index} title={account} value={totals.byAccount[account] ?? 0} on={selectedRowList.some(row => row.account === account)} />)}
    </svg>
  )
}

function CauseDetail({ causeId }: { causeId: string | undefined }) {
  const cause = causeId ? causeById.get(causeId) : undefined
  if (!cause) return <div className="monthly-detail"><p>해당하는 원인이 없습니다.</p></div>
  const total = totals.byCause[cause.id] ?? 0
  return (
    <section className="monthly-detail" aria-label="선택한 원인 상세">
      <h3>{cause.label}<span className="monthly-tag">{cause.tag}</span> <span className={tone(total < 0)}>{signed(total)}</span></h3>
      <p>{cause.detail}</p>
      <ul className="monthly-cause-list">
        {links.filter(link => link.cause === cause.id).map(link => {
          const row = rowById.get(link.row)
          return row && <li key={link.row}><span>{row.org} · {row.account}</span><b className={tone(link.value < 0)}>{signed(link.value)}</b></li>
        })}
      </ul>
      <p className="monthly-foot">근거 소명: {cause.docs}. 연결 규칙 — 소명서 한 건이 (원인, 조직, 계정, 금액)을 가집니다. 조직·계정 금액은 연결된 소명 금액의 합이고, 계정 실적에서 계획을 뺀 값과 같아야 합니다.</p>
    </section>
  )
}

export function Causes({ scope }: { scope: string }) {
  const [filter, setFilter] = useState<Filter>('all')
  const [picked, setPicked] = useState('c1')
  const shown = causes.filter(cause => keep(cause, filter))
  const selected = shown.some(({ id }) => id === picked) ? picked : shown[0]?.id
  const subtitle = <>소명서에 적힌 원인 · 조직 · 계정 · 금액을 그대로 이었습니다. 금액은 영업이익 영향 기준. <span className="monthly-check">원인 합계 {signed(sum(totals.byCause))} = 조직 합계 {signed(sum(totals.byOrg))} = 계정 합계 {signed(sum(totals.byAccount))} ✓</span></>
  return (
    <Panel title="원인별 영향 경로 — 무엇이 어느 조직의 어떤 계정을 움직였나" subtitle={subtitle} unit="백만원">
      <div className="insights-card-body">
        <div className="monthly-controls">
          <ChoiceGroup label="원인 범위" options={filters} selected={filter} onChange={setFilter} />
          <div className="monthly-legend"><span><i className="box gain" />이익 증가</span><span><i className="box loss" />이익 감소</span><span>선 굵기 = 금액</span></div>
        </div>
        <div className="insights-scroll"><Flow shown={shown} selected={selected} scope={scope} onPick={setPicked} /></div>
        <CauseDetail causeId={selected} />
      </div>
    </Panel>
  )
}
