import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { CURRENT, YEAR, type Metric } from './monthlyData'
import {
  ALL, isBad, kindsIn, metricLabel, monthLabel, num, percent, rateName, scopeLabel, series, signed, stats, tone, type Series,
} from './monthlyModel'
import { Panel } from './ui'

const RIGHT = 14, TOP = 16, BOTTOM = 28
const METRICS: readonly Metric[] = ['rev', 'cost', 'op']

/** 보기 좋은 눈금 간격(1·2·2.5·5 × 10ⁿ)으로 범위를 넓힌다. */
export function niceRange(low: number, high: number, ticks = 4) {
  const raw = (high - low) / ticks
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(factor => factor * magnitude).find(value => value >= raw) ?? raw
  return { low: Math.floor(low / step) * step, high: Math.ceil(high / step) * step, step }
}

/** 추이가 읽는 자료. 합성 스냅샷 대신 실데이터를 넘기면 그 값만 그린다. */
export interface TrendSource { year: number; last: number; series: Partial<Record<Metric, Series>> }

function Plot({ data, year, metric, month, onPick }: { data: Series; year: number; metric: Metric; month: number; onPick: (index: number) => void }) {
  const plotRef = useRef<HTMLDivElement>(null)
  const [{ width, height }, setSize] = useState({ width: 640, height: 240 })
  useEffect(() => {
    const plot = plotRef.current
    if (!plot || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([{ contentRect }]) => {
      if (contentRect.width > 0 && contentRect.height > 0) {
        setSize({ width: contentRect.width, height: contentRect.height })
      }
    })
    observer.observe(plot)
    return () => observer.disconnect()
  }, [])
  const { plans, actuals } = data
  const values = [...plans, ...actuals]
  const { low, high, step } = niceRange(Math.min(...values) * 0.98, Math.max(...values) * 1.01)
  const left = width < 420 ? 70 : 88
  const column = (width - left - RIGHT) / plans.length
  const x = (index: number) => left + column * (index + 0.5)
  const y = (value: number) => TOP + (high - value) / (high - low) * (height - TOP - BOTTOM)
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step)
  const points = (list: number[]) => list.map((value, index) => `${x(index)},${y(value)}`).join(' ')
  const keyDown = (event: KeyboardEvent, index: number) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      onPick(index)
      return
    }
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
    event.preventDefault()
    const next = index + (event.key === 'ArrowRight' ? 1 : -1)
    if (next < 0 || next >= plans.length) return
    event.currentTarget.parentNode?.querySelectorAll<SVGGElement>('.monthly-hit')[next]?.focus()
    onPick(next)
  }
  return (
    <div ref={plotRef} className="monthly-trend-canvas">
      <svg className="monthly-plot monthly-trend-plot" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="월별 계획과 실적 추이">
        <rect x={x(month) - column / 2} y={TOP - 8} width={column} height={height - TOP - BOTTOM + 8} rx="6" className="monthly-plot-focus" />
        {ticks.map(tick => <g key={tick}><line className="monthly-grid" x1={left} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} /><text x={left - 8} y={y(tick) + 4} textAnchor="end">{num(tick)}</text></g>)}
        {actuals.map((actual, index) => isBad(metric, plans[index], actual) && <line key={index} className="monthly-miss" x1={x(index)} x2={x(index)} y1={y(plans[index])} y2={y(actual)} />)}
        <polyline className="monthly-plan-line" points={points(plans)} />
        <polyline className="monthly-actual-line" points={points(actuals)} />
        {plans.map((plan, index) => <circle key={index} cx={x(index)} cy={y(plan)} r="3.5" className="monthly-plan-point" />)}
        {actuals.map((actual, index) => <circle key={index} cx={x(index)} cy={y(actual)} r={index === month ? 6 : 4} className={index === month ? 'monthly-actual-point on' : 'monthly-actual-point'} />)}
        {plans.map((_, index) => (
          <g key={index} role="button" tabIndex={index === month ? 0 : -1} aria-pressed={index === month} aria-label={`${year}년 ${monthLabel(index)} 보기`}
            className="monthly-hit" onClick={() => onPick(index)} onKeyDown={event => keyDown(event, index)}>
            <rect x={x(index) - column / 2} y={TOP - 8} width={column} height={height - TOP} />
            <text x={x(index)} y={height - 8} textAnchor="middle" className={index === month ? 'month-on' : undefined}>{monthLabel(index)}</text>
          </g>
        ))}
      </svg>
    </div>
  )
}

function MonthDetail({ data, year, metric, month }: { data: Series; year: number; metric: Metric; month: number }) {
  const now = stats(data, month)
  const rate = rateName(metric)
  return (
    <section className="monthly-detail monthly-trend-detail" aria-label="선택한 월 상세">
      <h3>{year}년 {monthLabel(month)}</h3>
      <dl className="monthly-row">
        <div><dt>계획</dt><dd>{num(now.plan)}</dd></div>
        <div><dt>실적</dt><dd>{num(now.actual)}</dd></div>
        <div><dt>계획 대비 증감</dt><dd className={tone(isBad(metric, now.plan, now.actual))}>{signed(now.actual - now.plan)}</dd></div>
        <div><dt>{rate}</dt><dd className={tone(isBad(metric, now.plan, now.actual))}>{percent(now.rate)}</dd></div>
        <div className="sep"><dt>누계 {rate} (1~{month + 1}월)</dt><dd className={tone(isBad(metric, now.ytdPlan, now.ytdActual))}>{percent(now.ytdRate)}</dd></div>
      </dl>
    </section>
  )
}

export function MonthlyTrend({ scope, source }: { scope: string; source?: TrendSource }) {
  const kinds = source ? METRICS.filter(item => source.series[item]) : kindsIn(scope)
  const year = source?.year ?? YEAR
  const last = source?.last ?? CURRENT
  const [chosen, setChosen] = useState<Metric>('op')
  const [month, setMonth] = useState(last)
  const metric = kinds.includes(chosen) ? chosen : kinds.includes('op') ? 'op' : kinds[0]
  const data = source ? source.series[metric] : series(scope, metric)
  const scopeName = scope === ALL ? '' : `${scopeLabel(scope)} `
  const subtitle = `${year}년 1~${last + 1}월 · 월을 선택하면 계획과 실적의 차이를 볼 수 있습니다.`
  return (
    <Panel title={`월별 ${scopeName}${metricLabel[metric]} 추이`} subtitle={subtitle} unit>
      <div className="insights-card-body">
        <div className="monthly-controls">
          <div className="seg" role="group" aria-label="지표">
            {METRICS.map(item => (
              <button key={item} type="button" aria-pressed={item === metric} disabled={!kinds.includes(item)}
                title={kinds.includes(item) ? undefined : '이 조직에는 없는 지표'} onClick={() => setChosen(item)}>{metricLabel[item]}</button>
            ))}
          </div>
          <div className="monthly-legend">
            <span><i className="plan" />계획</span><span><i />실적</span><span><i className="miss" />{metric === 'cost' ? '계획 초과' : '계획 미달'}</span>
          </div>
        </div>
        {data && <>
          <Plot data={data} year={year} metric={metric} month={month} onPick={setMonth} />
          <MonthDetail data={data} year={year} metric={metric} month={month} />
        </>}
      </div>
    </Panel>
  )
}
