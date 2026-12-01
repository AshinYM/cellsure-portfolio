import { useState } from 'react'
import { accounts } from './monthlyData'
import { ChoiceGroup, Panel, delta } from './ui'

const factors = [
  { id: 'prices', label: '원자재 국제시세 상승', impact: -1480000, scope: 'common', affected: [0, 1], detail: '리튬·전해질 단가 상승이 생산1·2본부와 구매실에 함께 영향을 미쳤습니다.', evidence: 'DOC-104 외 4건' },
  { id: 'repairs', label: '노후 설비 긴급 보수', impact: -640000, scope: 'common', affected: [0, 1], detail: '생산라인의 노후 설비를 긴급 보수하면서 수선비와 외주비가 계획을 초과했습니다.', evidence: 'DOC-112 외 2건' },
  { id: 'orders', label: '신규 OEM 물량 수주', impact: 480000, scope: 'local', affected: [2], detail: '영업본부의 유럽향 신규 OEM 물량 조기 선적으로 제품매출이 계획을 웃돌았습니다.', evidence: 'DOC-119 외 1건' },
  { id: 'timing', label: '마케팅 집행 이연', impact: 230000, scope: 'local', affected: [3], detail: '브랜드 캠페인 집행이 11월로 미뤄지면서 10월 판매관리비가 줄었습니다.', evidence: 'DOC-125 외 1건' },
] as const
const filters = [{ id: 'all', label: '전체' }, { id: 'common', label: '전사 공통' }, { id: 'local', label: '국소 원인' }] as const
const rowY = (index: number) => 38 + index * 57
const nodeWidth = 244

function CauseNode({ x, y, title, label, active, loss }: {
  x: number; y: number; title: string; label: string; active: boolean; loss: boolean
}) {
  return (
    <g transform={`translate(${x},${y})`} className={`insights-cause-node ${active ? 'is-current' : ''} ${loss ? 'insights-loss' : 'insights-gain'}`}>
      <rect width={nodeWidth} height="45" rx="6" />
      <rect className="insights-cause-accent" width="4" height="45" rx="2" />
      <text x="14" y="18">{title}</text>
      <text className="insights-cause-sub num" x="14" y="35">{label}</text>
    </g>
  )
}

function CauseDiagram({ visible, selected, onSelect }: {
  visible: readonly (typeof factors)[number][]
  selected: (typeof factors)[number]
  onSelect: (factor: (typeof factors)[number]) => void
}) {
  return (
    <div className="insights-scroll" role="region" aria-label="변동 원인과 영향 조직 흐름도" tabIndex={0}>
      <svg className="insights-plot insights-cause-plot" viewBox="0 0 890 266" role="group" aria-label="원인 · 영향 조직 · 계정">
        <text x="12" y="20" className="insights-cause-heading">변동 원인</text>
        <text x="323" y="20" className="insights-cause-heading">영향 조직</text>
        <text x="634" y="20" className="insights-cause-heading">손익 계정</text>
        {visible.flatMap((factor, index) => factor.affected.map((item) => (
          <path key={`${factor.id}-${item}`} className={`insights-cause-link ${factor === selected ? 'is-current' : ''}`}
            d={`M256 ${rowY(index) + 22} C289 ${rowY(index) + 22}, 290 ${rowY(item) + 22}, 323 ${rowY(item) + 22}`} />
        )))}
        {accounts.slice(0, 4).map((account, index) => {
          const active = selected.affected.some((item) => item === index)
          return (
            <g key={account.id} aria-hidden="true">
              <path className={`insights-cause-link ${active ? 'is-current' : ''}`} d={`M567 ${rowY(index) + 22} H634`} />
              <CauseNode x={323} y={rowY(index)} title={account.org} label={delta(account.gap)} active={active} loss={account.gap < 0} />
              <CauseNode x={634} y={rowY(index)} title={account.account} label={delta(account.gap)} active={active} loss={account.gap < 0} />
            </g>
          )
        })}
        {visible.map((factor, index) => (
          <g key={factor.id} role="button" tabIndex={0} aria-label={factor.label} aria-pressed={factor === selected} className="insights-cause-choice"
            onClick={() => onSelect(factor)} onKeyDown={(event) => {
              if (event.key !== 'Enter' && event.key !== ' ') return
              event.preventDefault()
              onSelect(factor)
            }}>
            <CauseNode x={12} y={rowY(index)} title={factor.label} label={delta(factor.impact)} active={selected === factor} loss={factor.impact < 0} />
          </g>
        ))}
      </svg>
    </div>
  )
}

export function Causes() {
  const [filter, setFilter] = useState<(typeof filters)[number]['id']>('all')
  const [picked, setPicked] = useState<(typeof factors)[number]['id']>('prices')
  const visible = factors.filter((factor) => filter === 'all' || filter === factor.scope)
  const selected = visible.find((factor) => factor.id === picked) ?? visible[0]
  return (
    <Panel title="변동 원인과 영향 조직" subtitle="원인을 고르면 영향 조직과 계정, 소명 근거를 함께 볼 수 있습니다." unit>
      <div className="insights-card-body">
        <ChoiceGroup label="변동 원인의 범위" options={filters} selected={filter} onChange={setFilter} />
        <CauseDiagram visible={visible} selected={selected} onSelect={(factor) => setPicked(factor.id)} />
        <section className="insights-detail" aria-label="선택한 변동 원인" aria-live="polite">
          <h3>{selected.label}</h3>
          <p>{selected.detail} <span className="muted">근거 {selected.evidence}</span></p>
        </section>
      </div>
    </Panel>
  )
}
