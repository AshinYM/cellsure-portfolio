import { useState, type KeyboardEvent } from 'react'
import { type Cause, type Link } from './monthlyData'
import { ALL, causeTotals, orgsOfCause, signed, syntheticSource, tone, type CauseSource } from './monthlyModel'
import { fitLabel } from './flowLabel'
import { ChoiceGroup, Panel } from './ui'

/** 원인 범위 선택지. keep이 true인 원인만 남긴다. */
export interface CauseFilter { id: string; label: string; keep: (cause: Cause, source: CauseSource) => boolean }

const syntheticFilters: readonly CauseFilter[] = [
  { id: 'all', label: '전체', keep: () => true },
  { id: 'multi', label: '여러 조직에 걸친 원인', keep: (cause, source) => orgsOfCause(cause.id, source).size > 1 },
  { id: 'single', label: '한 조직 원인', keep: (cause, source) => orgsOfCause(cause.id, source).size === 1 },
]

// 열 간격 140px로 금액 라벨이 박스에 가리지 않게, 좌우 여백 10px 대칭(QA 인사이트 #2). 세로는 촘촘하게(#3)
const NODE_W = 200, NODE_H = 40, GAP = 8, TOP = 26
const COLUMNS = [10, 350, 690] as const
const TITLE_X = 14
const TITLE_ROOM = NODE_W - TITLE_X - 8
const sum = (values: Record<string, number>) => Object.values(values).reduce((total, value) => total + value, 0)
const maxOf = ({ links, rows }: CauseSource) => Math.max(...links.map(({ value }) => Math.abs(value)), ...rows.map(({ impact }) => Math.abs(impact)), 1)
const rowAt = (index: number) => TOP + index * (NODE_H + GAP)
const middle = (index: number) => rowAt(index) + NODE_H / 2
const curve = (x1: number, y1: number, x2: number, y2: number) => `M${x1} ${y1} C${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`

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
      <title>{title}</title>
      <text className="title" x={TITLE_X} y="16">{fitLabel(title, TITLE_ROOM)}</text>
      <text x={TITLE_X} y="33" className={value < 0 ? 'label-loss' : 'label-gain'}>{signed(value)}</text>
    </g>
  )
}

type CauseTotals = ReturnType<typeof causeTotals>

/** 원인→조직 선은 (원인, 조직)마다 하나로 합친다. 같은 조직의 계정 여러 개가 같은 자리에 겹쳐 그려지지 않게(QA 인사이트 #1) */
function causeOrgEdges(links: readonly Link[], rowById: ReadonlyMap<string, { org: string }>): { cause: string; org: string; value: number }[] {
  const edges = new Map<string, { cause: string; org: string; value: number }>()
  for (const link of links) {
    const org = rowById.get(link.row)?.org
    if (org === undefined) continue
    const key = `${link.cause}|${org}`
    const previous = edges.get(key)
    edges.set(key, { cause: link.cause, org, value: (previous?.value ?? 0) + link.value })
  }
  return [...edges.values()]
}

function Flow({ source, shown, visibleLinks, totals, selected, onPick }: {
  source: CauseSource
  shown: readonly Cause[]
  visibleLinks: readonly Link[]
  totals: CauseTotals
  selected: string
  onPick: (id: string) => void
}) {
  const orgs = Object.keys(totals.byOrg)
  const accounts = Object.keys(totals.byAccount)
  const rowById = new Map(source.rows.map(row => [row.id, row]))
  const maxValue = maxOf(source)
  const strokeOf = (value: number) => Math.max(2, Math.abs(value) / maxValue * 16)
  const visibleRows = source.rows.filter(({ id }) => Object.hasOwn(totals.byRow, id))
  const height = TOP + Math.max(shown.length, orgs.length, accounts.length) * (NODE_H + GAP) + 6
  const causeY = new Map(shown.map((cause, index) => [cause.id, middle(index)]))
  const orgY = new Map(orgs.map((org, index) => [org, middle(index)]))
  const accountY = new Map(accounts.map((account, index) => [account, middle(index)]))
  const selectedTotals = causeTotals(visibleLinks.filter(({ cause }) => cause === selected), source)
  const selectedRowList = visibleRows.filter(({ id }) => Object.hasOwn(selectedTotals.byRow, id))
  const rowEdges = visibleRows.map(row => {
    const on = Object.hasOwn(selectedTotals.byRow, row.id)
    return { row, on, value: on ? selectedTotals.byRow[row.id] : totals.byRow[row.id], y1: orgY.get(row.org) ?? 0, y2: accountY.get(row.account) ?? 0 }
  })
  return (
    <svg className="monthly-plot monthly-flow" viewBox={`0 0 900 ${height}`} role="group" aria-label="원인 · 조직 · 계정 연결">
      <text x={COLUMNS[0] + 2} y="18" className="column-head">원인 (소명서)</text>
      <text x={COLUMNS[1] + 2} y="18" className="column-head">조직</text>
      <text x={COLUMNS[2] + 2} y="18" className="column-head">계정</text>
      {causeOrgEdges(visibleLinks, rowById).map(({ cause, org, value }) => {
        const from = causeY.get(cause)
        if (from === undefined) return null
        return <path key={`${cause}-${org}`} data-edge="cause-org" className={`monthly-link ${value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[0] + NODE_W, from, COLUMNS[1], orgY.get(org) ?? 0)} strokeWidth={strokeOf(value)} strokeOpacity={cause === selected ? 0.85 : 0.14} />
      })}
      {rowEdges.map(({ row, on, value, y1, y2 }) => (
        <path key={row.id} className={`monthly-link ${value < 0 ? 'neg' : 'pos'}`} d={curve(COLUMNS[1] + NODE_W, y1, COLUMNS[2], y2)} strokeWidth={strokeOf(value)} strokeOpacity={on ? 0.85 : 0.14} />
      ))}
      {shown.map((cause, index) => <Node key={cause.id} x={COLUMNS[0]} index={index} title={cause.label} value={totals.byCause[cause.id] ?? 0} on={cause.id === selected} onPick={() => onPick(cause.id)} />)}
      {orgs.map((org, index) => <Node key={org} x={COLUMNS[1]} index={index} title={source.label(org)} value={totals.byOrg[org] ?? 0} on={selectedRowList.some(row => row.org === org)} />)}
      {accounts.map((account, index) => <Node key={account} x={COLUMNS[2]} index={index} title={account} value={totals.byAccount[account] ?? 0} on={selectedRowList.some(row => row.account === account)} />)}
      {/* 금액 라벨은 노드 뒤에 그려 박스에 가리지 않게, 선 굵기만큼 띄운다(QA 인사이트 #2) */}
      {rowEdges.filter(({ on }) => on).map(({ row, value, y1, y2 }) => (
        <text key={`label-${row.id}`} x={(COLUMNS[1] + NODE_W + COLUMNS[2]) / 2} y={(y1 + y2) / 2 - strokeOf(value) / 2 - 4} textAnchor="middle" className={`monthly-link-label ${value < 0 ? 'label-loss' : 'label-gain'}`}>{signed(value)}</text>
      ))}
    </svg>
  )
}

function CauseDetail({ source, causeId, scope, visibleLinks, totals }: {
  source: CauseSource; causeId: string; scope: string; visibleLinks: readonly Link[]; totals: CauseTotals
}) {
  const cause = source.causes.find(({ id }) => id === causeId)
  if (!cause) return null
  const rowById = new Map(source.rows.map(row => [row.id, row]))
  const total = totals.byCause[cause.id] ?? 0
  const showExplanation = scope === ALL || orgsOfCause(causeId, source).size === 1
  return (
    <section className="monthly-detail" aria-label="선택한 원인 상세">
      <h3>{cause.label}<span className="monthly-tag">{cause.tag}</span>{cause.badges?.map(badge => <span key={badge} className="monthly-tag">{badge}</span>)} <span className={tone(total < 0)}>{signed(total)}</span></h3>
      {showExplanation && <p>{cause.detail}</p>}
      <ul className="monthly-cause-list">
        {visibleLinks.filter(link => link.cause === cause.id).map(link => {
          const row = rowById.get(link.row)
          return row && <li key={link.row}><span>{source.label(row.org)} · {row.account}</span><b className={tone(link.value < 0)}>{signed(link.value)}</b></li>
        })}
      </ul>
      {showExplanation && cause.docs !== '—' && <p className="monthly-foot">근거 소명 {cause.docs}</p>}
    </section>
  )
}

export function Causes({ scope, source = syntheticSource, filters = syntheticFilters }: {
  scope: string; source?: CauseSource; filters?: readonly CauseFilter[]
}) {
  const [filter, setFilter] = useState(filters[0].id)
  const [picked, setPicked] = useState('')
  const active = filters.find(({ id }) => id === filter) ?? filters[0]
  const rowById = new Map(source.rows.map(row => [row.id, row]))
  const matchingCauses = new Set(source.causes.filter(cause => active.keep(cause, source)).map(({ id }) => id))
  const visibleLinks = source.links.filter(({ cause, row }) => matchingCauses.has(cause) && (scope === ALL || rowById.get(row)?.org === scope))
  const totals = causeTotals(visibleLinks, source)
  const shown = source.causes.filter(({ id }) => Object.hasOwn(totals.byCause, id))
  const selected = shown.some(({ id }) => id === picked) ? picked : shown[0]?.id
  const scopeName = scope === ALL ? ALL : source.label(scope)
  const subtitle = <>무엇이 어느 조직의 어떤 계정을 움직였는지 영업이익 영향 기준으로 봅니다. {selected && <span className="monthly-check">{scopeName} · 표시된 원인 합계 {signed(sum(totals.byCause))}</span>}</>
  return (
    <Panel title="원인별 영향 경로" subtitle={subtitle} unit={Boolean(selected)}>
      <div className="insights-card-body">
        <div className="monthly-controls">
          <ChoiceGroup label="원인 범위" options={filters} selected={filter} onChange={setFilter} />
          <div className="monthly-legend"><span><i className="box gain" />이익 증가</span><span><i className="box loss" />이익 감소</span><span>선 굵기 = 금액</span></div>
        </div>
        {selected ? <>
          <div className="insights-scroll"><Flow source={source} shown={shown} visibleLinks={visibleLinks} totals={totals} selected={selected} onPick={setPicked} /></div>
          <CauseDetail source={source} causeId={selected} scope={scope} visibleLinks={visibleLinks} totals={totals} />
        </> : <div className="monthly-detail"><p>이 범위에 연결된 원인이 없습니다.</p></div>}
      </div>
    </Panel>
  )
}
