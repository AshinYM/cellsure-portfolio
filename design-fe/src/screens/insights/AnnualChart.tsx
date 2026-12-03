import { formatMonthLong } from '../../domain/format'
import type { AnnualCase } from './annualModel'
import { thousands } from './ui'

const W = 900, H = 330, LEFT = 90, RIGHT = 16, TOP = 22, BOTTOM = 42, MID = 12
const COLUMN = (W - LEFT - RIGHT - MID) / 24
const x = (index: number) => LEFT + COLUMN * (index + 0.5) + (index >= 12 ? MID : 0)
const LABELED = [0, 5, 11, 12, 17, 23]

function scale(values: number[]) {
  const min = Math.min(...values)
  const max = Math.max(...values)
  const raw = (max - min) / 4 || Math.abs(max) || 1
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(factor => factor * magnitude).find(value => value >= raw) ?? raw
  const low = Math.floor(min / step) * step
  const high = Math.max(Math.ceil(max / step) * step, low + step)
  return { low, high, step, y: (value: number) => TOP + (high - value) / (high - low || 1) * (H - TOP - BOTTOM) }
}

/** null을 건너뛰고 이어진 구간마다 선을 끊는다. */
function segments(values: readonly (number | null)[], offset: number, y: (value: number) => number) {
  const runs: string[][] = [[]]
  values.forEach((value, index) => {
    if (value === null) { runs.push([]); return }
    runs[runs.length - 1].push(`${x(index + offset)},${y(value)}`)
  })
  return runs.filter(run => run.length > 1).map(run => run.join(' '))
}

export function AnnualChart({ item }: { item: AnnualCase }) {
  const known = (list: readonly (number | null)[] | null) => (list ?? []).filter((value): value is number => value !== null)
  const values = [...known(item.actual), ...known(item.submitted), ...known(item.low), ...known(item.high), ...known(item.baseline)]
  if (!values.length) return <p className="annual-empty">표시할 실적과 제출 계획이 없습니다.</p>
  const { low, high, step, y } = scale(values)
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step)
  const divider = LEFT + COLUMN * 12 + MID / 2
  const band = item.low && item.high
    ? [...item.high.map((value, index) => `${x(12 + index)},${y(value)}`), ...item.low.map((value, index) => `${x(12 + index)},${y(value)}`).reverse()].join(' ')
    : null
  const label = (index: number) => index < 12 ? item.actualMonths[index].slice(2).replace('-', '.') : `${String(item.planYear).slice(2)}.${String(index - 11).padStart(2, '0')}`
  const planLabel = item.baseline ? `${item.planYear}년 기준선 · 제출 계획` : `${item.planYear}년 제출 계획`
  return (
    <svg className="annual-plot" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${formatMonthLong(item.actualMonths[0])}부터 ${formatMonthLong(item.actualMonths[11])}까지의 확정 실적과 ${item.planYear}년 제출 계획`}>
      {ticks.map(tick => <g key={tick}><line className="annual-grid" x1={LEFT} x2={W - RIGHT} y1={y(tick)} y2={y(tick)} /><text x={LEFT - 8} y={y(tick) + 4} textAnchor="end">{thousands(tick, false)}</text></g>)}
      <line className="annual-divider" x1={divider} x2={divider} y1={TOP - 8} y2={H - BOTTOM} />
      <text x={LEFT + 4} y={TOP - 6}>과거 확정 실적</text>
      <text x={divider + 8} y={TOP - 6}>{planLabel}</text>
      {band && <polygon className="annual-band" points={band} />}
      {item.baseline && <polyline className="annual-baseline" points={item.baseline.map((value, index) => `${x(12 + index)},${y(value)}`).join(' ')} />}
      {segments(item.actual, 0, y).map(points => <polyline key={points} className="annual-actual" points={points} />)}
      {segments(item.submitted, 12, y).map(points => <polyline key={points} className="annual-plan-line" points={points} />)}
      {item.actual.map((value, index) => value === null ? null : (
        <circle key={item.actualMonths[index]} className="annual-actual-point" cx={x(index)} cy={y(value)} r="3.5">
          <title>{`${formatMonthLong(item.actualMonths[index])} 확정 실적 ${thousands(value, false)}`}</title>
        </circle>
      ))}
      {item.submitted.map((value, index) => {
        if (value === null) return null
        const outside = Boolean(item.low && item.high && (value < item.low[index] || value > item.high[index]))
        return (
          <circle key={index} className={outside ? 'annual-submitted outside' : 'annual-submitted'} cx={x(12 + index)} cy={y(value)} r={outside ? '4.5' : '3.5'}>
            <title>{`${item.planYear}년 ${index + 1}월 제출 계획 ${thousands(value, false)}${outside ? ' · 참고 범위 밖' : ''}`}</title>
          </circle>
        )
      })}
      {LABELED.map(index => <text key={index} x={x(index)} y={H - 16} textAnchor="middle">{label(index)}</text>)}
    </svg>
  )
}
