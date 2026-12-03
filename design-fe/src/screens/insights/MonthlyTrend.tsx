import { useState, type KeyboardEvent } from 'react'
import { CURRENT, YEAR, type Metric } from './monthlyData'
import {
  ALL, isBad, kindsIn, metricLabel, missCount, monthLabel, num, percent, rateName, series, signed, stats, tone,
} from './monthlyModel'
import { Panel } from './ui'

const W = 900, H = 300, LEFT = 70, RIGHT = 20, TOP = 26, BOTTOM = 40
const METRICS: readonly Metric[] = ['rev', 'cost', 'op']

/** 보기 좋은 눈금 간격(1·2·2.5·5 × 10ⁿ)으로 범위를 넓힌다. */
export function niceRange(low: number, high: number, ticks = 4) {
  const raw = (high - low) / ticks
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(factor => factor * magnitude).find(value => value >= raw) ?? raw
  return { low: Math.floor(low / step) * step, high: Math.ceil(high / step) * step, step }
}

function Plot({ metric, scope, month, onPick }: { metric: Metric; scope: string; month: number; onPick: (index: number) => void }) {
  const { plans, actuals } = series(scope, metric)
  const values = [...plans, ...actuals]
  const { low, high, step } = niceRange(Math.min(...values) * 0.98, Math.max(...values) * 1.01)
  const column = (W - LEFT - RIGHT) / plans.length
  const x = (index: number) => LEFT + column * (index + 0.5)
  const y = (value: number) => TOP + (high - value) / (high - low) * (H - TOP - BOTTOM)
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step)
  const points = (list: number[]) => list.map((value, index) => `${x(index)},${y(value)}`).join(' ')
  const keyDown = (event: KeyboardEvent, index: number) => {
    const next = event.key === 'ArrowRight' ? index + 1 : event.key === 'ArrowLeft' ? index - 1 : null
    if (next === null || next < 0 || next >= plans.length) return
    event.preventDefault()
    onPick(next)
  }
  return (
    <svg className="monthly-plot" viewBox={`0 0 ${W} ${H}`} role="group" aria-label="월별 계획과 실적 추이">
      <rect x={x(month) - column / 2} y={TOP - 10} width={column} height={H - TOP - BOTTOM + 10} rx="6" className="monthly-plot-focus" />
      {ticks.map(tick => <g key={tick}><line className="monthly-grid" x1={LEFT} x2={W - RIGHT} y1={y(tick)} y2={y(tick)} /><text x={LEFT - 8} y={y(tick) + 4} textAnchor="end">{num(tick)}</text></g>)}
      {actuals.map((actual, index) => isBad(metric, plans[index], actual) && <line key={index} className="monthly-miss" x1={x(index)} x2={x(index)} y1={y(plans[index])} y2={y(actual)} />)}
      <polyline className="monthly-plan-line" points={points(plans)} />
      <polyline className="monthly-actual-line" points={points(actuals)} />
      {plans.map((plan, index) => <circle key={index} cx={x(index)} cy={y(plan)} r="3.5" className="monthly-plan-point" />)}
      {actuals.map((actual, index) => <circle key={index} cx={x(index)} cy={y(actual)} r={index === month ? 6 : 4} className={index === month ? 'monthly-actual-point on' : 'monthly-actual-point'} />)}
      {actuals.map((actual, index) => {
        const bad = isBad(metric, plans[index], actual)
        if (!bad && index !== month) return null
        return <text key={index} x={x(index)} y={y(actual) + (actual < plans[index] ? 20 : -12)} textAnchor="middle" className={`label-${tone(bad)}`}>{signed(actual - plans[index])}</text>
      })}
      {plans.map((_, index) => (
        <g key={index} role="button" tabIndex={index === month ? 0 : -1} aria-pressed={index === month} aria-label={`${YEAR}년 ${monthLabel(index)} 보기`}
          className="monthly-hit" onClick={() => onPick(index)} onKeyDown={event => keyDown(event, index)}>
          <rect x={x(index) - column / 2} y={TOP - 10} width={column} height={H - TOP - 10} />
          <text x={x(index)} y={H - 14} textAnchor="middle" className={index === month ? 'month-on' : undefined}>{monthLabel(index)}</text>
        </g>
      ))}
    </svg>
  )
}

function MonthDetail({ metric, scope, month }: { metric: Metric; scope: string; month: number }) {
  const now = stats(series(scope, metric), month)
  const rate = rateName(metric)
  return (
    <section className="monthly-detail" aria-label="선택한 월 상세">
      <h3>{YEAR}년 {monthLabel(month)}</h3>
      <dl className="monthly-row">
        <div><dt>계획</dt><dd>{num(now.plan)}</dd></div>
        <div><dt>실적</dt><dd>{num(now.actual)}</dd></div>
        <div><dt>{rate}</dt><dd className={tone(isBad(metric, now.plan, now.actual))}>{percent(now.rate)}</dd></div>
        <div className="sep"><dt>누계 {rate} (1~{month + 1}월)</dt><dd className={tone(isBad(metric, now.ytdPlan, now.ytdActual))}>{percent(now.ytdRate)}</dd></div>
      </dl>
    </section>
  )
}

export function MonthlyTrend({ scope }: { scope: string }) {
  const kinds = kindsIn(scope)
  const [chosen, setChosen] = useState<Metric>('op')
  const [month, setMonth] = useState(CURRENT)
  const metric = kinds.includes(chosen) ? chosen : kinds.includes('op') ? 'op' : kinds[0]
  const data = series(scope, metric)
  const total = stats(data, CURRENT)
  const scopeName = scope === ALL ? '' : `${scope} `
  const subtitle = `1~${CURRENT + 1}월 중 ${missCount(data, metric)}개월이 계획에 ${metric === 'cost' ? '비해 초과' : '못 미침'} · 누계 ${rateName(metric)} ${percent(total.ytdRate)} (계획 대비 ${signed(total.ytdActual - total.ytdPlan)}). 월을 누르면 아래에 당월·누계·전년 동기 값이 나옵니다.`
  return (
    <Panel title={`${YEAR}년 월별 ${scopeName}${metricLabel[metric]} 추이 — 계획 vs 실적`} subtitle={subtitle} unit="백만원">
      <div className="insights-card-body">
        <div className="monthly-controls">
          <div className="seg" role="group" aria-label="지표">
            {METRICS.map(item => (
              <button key={item} type="button" aria-pressed={item === metric} disabled={!kinds.includes(item)}
                title={kinds.includes(item) ? undefined : '이 조직에는 없는 지표'} onClick={() => setChosen(item)}>{metricLabel[item]}</button>
            ))}
          </div>
          <div className="monthly-legend">
            <span><i className="plan" />계획</span><span><i />실적</span><span><i className="miss" />계획에 못 미친 달 (비용은 초과한 달)</span>
          </div>
        </div>
        <div className="insights-scroll"><Plot metric={metric} scope={scope} month={month} onPick={setMonth} /></div>
        <MonthDetail metric={metric} scope={scope} month={month} />
      </div>
    </Panel>
  )
}
