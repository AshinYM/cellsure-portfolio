import { CURRENT, rows } from './monthlyData'
import { bridge, monthLabel, num, signed, signedPercent, type BridgeStep } from './monthlyModel'
import { Panel } from './ui'

const W = 900, H = 330, LEFT = 70, RIGHT = 20, TOP = 36, BOTTOM = 44
/** 세로축은 6,000부터 시작한다(물결 표시 아래 생략). */
const LOW = 6000, HIGH = 9000, STEP = 1000

type Column = { label: string; total: number } | ({ total?: undefined } & BridgeStep)

const y = (value: number) => TOP + (HIGH - value) / (HIGH - LOW) * (H - TOP - BOTTOM)

/** 화살표 막대: 몸통은 막대의 절반 두께, 끝은 증감 방향을 가리킨다. */
function arrow(cx: number, step: BridgeStep, shaft: number, head: number) {
  const from = y(step.before)
  const to = y(step.after)
  const length = Math.min(16, Math.abs(to - from) * 0.45)
  const neck = to + (step.value >= 0 ? 1 : -1) * length
  return [[cx - shaft / 2, from], [cx + shaft / 2, from], [cx + shaft / 2, neck], [cx + head / 2, neck], [cx, to], [cx - head / 2, neck], [cx - shaft / 2, neck]]
    .map(point => point.join(',')).join(' ')
}

function Plot() {
  const { plan, actual, steps } = bridge()
  const month = monthLabel(CURRENT)
  const columns: Column[] = [{ label: `${month} 계획`, total: plan }, ...steps, { label: `${month} 실적`, total: actual }]
  const width = (W - LEFT - RIGHT) / columns.length
  const x = (index: number) => LEFT + width * (index + 0.5)
  const bar = Math.min(64, width * 0.58)
  const shaft = bar / 2
  const head = bar * 0.8
  const ticks = Array.from({ length: (HIGH - LOW) / STEP + 1 }, (_, index) => LOW + index * STEP)
  return (
    <svg className="monthly-plot" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`영업이익 증감 요인: ${columns.map(column => column.total === undefined ? `${column.label} ${signed(column.value)}` : `${column.label} ${num(column.total)}`).join(', ')}`}>
      {ticks.map(tick => <g key={tick}><line className="monthly-grid" x1={LEFT} x2={W - RIGHT} y1={y(tick)} y2={y(tick)} /><text x={LEFT - 8} y={y(tick) + 4} textAnchor="end">{num(tick)}</text></g>)}
      <path d={`M${LEFT - 14} ${y(LOW) - 4} l5 -5 l5 5 l5 -5`} className="monthly-break" />
      {columns.map((column, index) => {
        const cx = x(index)
        const end = column.total ?? column.after
        const half = column.total !== undefined ? bar / 2 : head / 2
        const nextHalf = columns[index + 1]?.total !== undefined ? bar / 2 : shaft / 2
        return (
          <g key={column.label}>
            {column.total !== undefined ? <>
              <rect x={cx - bar / 2} y={y(column.total)} width={bar} height={y(LOW) - y(column.total)} rx="2" className="monthly-total-bar" />
              <text x={cx} y={y(column.total) - 12} textAnchor="middle" className="label-ink">{num(column.total)}</text>
            </> : <>
              <polygon points={arrow(cx, column, shaft, head)} className={column.value >= 0 ? 'monthly-up' : 'monthly-down'} />
              <text x={cx} y={Math.min(y(column.before), y(column.after)) - 8} textAnchor="middle" className={column.value >= 0 ? 'label-gain' : 'label-loss'}>{signed(column.value)}</text>
            </>}
            {index < columns.length - 1 && <line x1={cx + half} x2={x(index + 1) - nextHalf} y1={y(end)} y2={y(end)} className="monthly-connector" />}
            <text x={cx} y={H - 18} textAnchor="middle" className={column.total !== undefined ? 'month-on' : undefined}>{column.label}</text>
          </g>
        )
      })}
    </svg>
  )
}

function Takeaway() {
  const { steps } = bridge()
  const [worst] = [...steps].sort((a, b) => a.value - b.value)
  const [best] = [...steps].sort((a, b) => b.value - a.value)
  const matched = rows.filter(({ account }) => account === worst.label)
  const plan = matched.reduce((sum, row) => sum + row.plan, 0)
  const actual = matched.reduce((sum, row) => sum + row.actual, 0)
  return (
    <div className="monthly-detail">
      <p>가장 크게 이익을 줄인 계정은 <b>{worst.label} {signed(worst.value)}</b>입니다 (계획 {num(plan)} → 실적 {num(actual)}, {signedPercent((actual / plan - 1) * 100)} 초과). 이익을 가장 크게 늘린 계정은 <b>{best.label} {signed(best.value)}</b>입니다.</p>
    </div>
  )
}

export function ProfitBridge() {
  const { plan, actual } = bridge()
  return (
    <Panel title={`계획 대비 영업이익 증감 요인 — ${monthLabel(CURRENT)} 계획 ${num(plan)} → 실적 ${num(actual)} (${signed(actual - plan)})`}
      subtitle="계획에서 출발해 계정별로 더하고 뺀 금액이 실적까지 어떻게 이어지는지 봅니다. 전사 기준입니다." unit="백만원">
      <div className="insights-card-body">
        <div className="monthly-controls end">
          <div className="monthly-legend"><span><i className="box total" />계획·실적</span><span><i className="box gain" />이익 증가 요인</span><span><i className="box loss" />이익 감소 요인</span></div>
        </div>
        <div className="insights-scroll"><Plot /></div>
        <p className="monthly-foot">세로축은 {num(LOW)}부터 시작합니다(물결 표시 아래 생략). 계정 순서: 매출 → 비용(초과 큰 순) → 절감 → 기타.</p>
        <Takeaway />
      </div>
    </Panel>
  )
}
