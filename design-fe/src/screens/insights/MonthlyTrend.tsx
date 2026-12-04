import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { formatAmount, formatDelta } from '../../domain/format'
import { CURRENT, YEAR, type Metric } from './monthlyData'
import {
  ALL, isBad, kindsIn, metricLabel, monthLabel, num, rateName, reportMetrics, reportStats, sampleReportSeries, scopeLabel, showRate, tone, type ReportSeries,
} from './monthlyModel'
import { Panel } from './ui'

const RIGHT = 14, TOP = 16, BOTTOM = 28

/** 보기 좋은 눈금 간격(1·2·2.5·5 × 10ⁿ)으로 범위를 넓힌다. */
export function niceRange(low: number, high: number, ticks = 4) {
  if (high === low) {
    const padding = Math.max(1, Math.abs(high) * 0.02)
    low -= padding
    high += padding
  }
  const raw = (high - low) / ticks
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map(factor => factor * magnitude).find(value => value >= raw) ?? raw
  return { low: Math.floor(low / step) * step, high: Math.ceil(high / step) * step, step }
}

/** 추이가 읽는 자료. 합성 스냅샷 대신 실데이터를 넘기면 그 값만 그린다. */
export interface TrendSource { year: number; last: number; series: Record<Metric, ReportSeries> }

/** 그래프 칸의 크기를 따라간다. 크기를 알 수 없으면 기본값(640×240)을 쓴다. */
function useElementSize() {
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
  return { plotRef, width, height }
}

/** 값이 비어 있는 달에서 끊어 이어 그릴 선분(점 두 개 이상)만 돌려준다. */
function lineSegments(list: (number | null)[], x: (index: number) => number, y: (value: number) => number) {
  const runs: string[][] = [[]]
  list.forEach((value, index) => {
    if (value === null) runs.push([])
    else runs[runs.length - 1].push(`${x(index)},${y(value)}`)
  })
  return runs.filter(run => run.length > 1).map(run => run.join(' '))
}

/** Enter·Space는 그 달을 고르고, 좌우 화살표는 이웃 달로 초점과 선택을 옮긴다. */
function plotKeyDown(event: KeyboardEvent, index: number, count: number, onPick: (index: number) => void) {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    onPick(index)
    return
  }
  if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return
  event.preventDefault()
  const next = index + (event.key === 'ArrowRight' ? 1 : -1)
  if (next < 0 || next >= count) return
  event.currentTarget.parentNode?.querySelectorAll<SVGGElement>('.monthly-hit')[next]?.focus()
  onPick(next)
}

function Plot({ data, year, metric, month, onPick }: { data: ReportSeries; year: number; metric: Metric; month: number; onPick: (index: number) => void }) {
  const { plotRef, width, height } = useElementSize()
  const plotted = (values: (string | null)[]) => values.map(value => value === null ? null : Number(value) / 1000)
  const plans = plotted(data.plans)
  const actuals = plotted(data.actuals)
  const values = [...plans, ...actuals].filter(value => value !== null)
  const minimum = Math.min(...values)
  const maximum = Math.max(...values)
  const padding = (maximum - minimum) * 0.05
  const { low, high, step } = niceRange(minimum - padding, maximum + padding)
  const left = width < 420 ? 70 : 88
  const column = (width - left - RIGHT) / plans.length
  const x = (index: number) => left + column * (index + 0.5)
  const y = (value: number) => TOP + (high - value) / (high - low) * (height - TOP - BOTTOM)
  const ticks = Array.from({ length: Math.round((high - low) / step) + 1 }, (_, index) => low + index * step)
  const segments = (list: (number | null)[]) => lineSegments(list, x, y)
  const keyDown = (event: KeyboardEvent, index: number) => plotKeyDown(event, index, plans.length, onPick)
  return (
    <div ref={plotRef} className="monthly-trend-canvas">
      <svg className="monthly-plot monthly-trend-plot" viewBox={`0 0 ${width} ${height}`} role="group" aria-label="월별 계획과 실적 추이">
        <rect x={x(month) - column / 2} y={TOP - 8} width={column} height={height - TOP - BOTTOM + 8} rx="6" className="monthly-plot-focus" />
        {ticks.map(tick => <g key={tick}><line className="monthly-grid" x1={left} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} /><text x={left - 8} y={y(tick) + 4} textAnchor="end">{num(tick)}</text></g>)}
        {actuals.map((actual, index) => {
          const plan = plans[index]
          return actual !== null && plan !== null && isBad(metric, plan, actual) &&
            <line key={index} className="monthly-miss" x1={x(index)} x2={x(index)} y1={y(plan)} y2={y(actual)} />
        })}
        {segments(plans).map(points => <polyline key={points} className="monthly-plan-line" points={points} />)}
        {segments(actuals).map(points => <polyline key={points} className="monthly-actual-line" points={points} />)}
        {plans.map((plan, index) => plan !== null && <circle key={index} cx={x(index)} cy={y(plan)} r="3.5" className="monthly-plan-point" />)}
        {actuals.map((actual, index) => actual !== null && <circle key={index} cx={x(index)} cy={y(actual)} r={index === month ? 6 : 4} className={index === month ? 'monthly-actual-point on' : 'monthly-actual-point'} />)}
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

function MonthDetail({ data, year, metric, month }: { data: ReportSeries; year: number; metric: Metric; month: number }) {
  const now = reportStats(data, month)
  const rate = rateName(metric)
  const shade = (diff: string | null) => diff === null ? undefined : tone(isBad(metric, 0, Number(diff)))
  return (
    <section className="monthly-detail monthly-trend-detail" aria-label="선택한 월 상세">
      <h3>{year}년 {monthLabel(month)}</h3>
      <dl className="monthly-row">
        <div><dt>계획</dt><dd>{formatAmount(now.plan)}</dd></div>
        <div><dt>실적</dt><dd>{formatAmount(now.actual)}</dd></div>
        <div><dt>계획 대비 증감</dt><dd className={shade(now.diff)}>{formatDelta(now.diff)}</dd></div>
        <div><dt>{rate}</dt><dd className={shade(now.diff)}>{showRate(now.rate)}</dd></div>
        <div className="sep"><dt>누계 {rate} (1~{month + 1}월)</dt><dd className={shade(now.ytdDiff)}>{showRate(now.ytdRate)}</dd></div>
      </dl>
    </section>
  )
}

export function MonthlyTrend({ scope, source }: { scope: string; source?: TrendSource }) {
  const kinds = source ? reportMetrics : kindsIn(scope)
  const year = source?.year ?? YEAR
  const last = source?.last ?? CURRENT
  const [chosen, setChosen] = useState<Metric>('op')
  const [month, setMonth] = useState(last)
  const metric = kinds.includes(chosen) ? chosen : kinds.includes('op') ? 'op' : kinds[0]
  const data = source ? source.series[metric] : sampleReportSeries(scope, metric)
  const hasValues = [...data.plans, ...data.actuals].some(value => value !== null)
  const scopeName = scope === ALL ? '' : `${scopeLabel(scope)} `
  const subtitle = source
    ? `${year}년 1~${last + 1}월 · 승인 집계 기준(별도) · 분석월 실적은 실적과 추정의 합계`
    : `${year}년 1~${last + 1}월 · 월을 선택하면 계획과 실적의 차이를 볼 수 있습니다.`
  return (
    <Panel title={`월별 ${scopeName}${metricLabel[metric]} 추이`} subtitle={subtitle} unit>
      <div className="insights-card-body">
        <div className="monthly-controls">
          <div className="seg" role="group" aria-label="지표">
            {reportMetrics.map(item => (
              <button key={item} type="button" aria-pressed={item === metric} disabled={!kinds.includes(item)}
                title={!source && !kinds.includes(item) ? '이 조직에는 없는 지표' : undefined} onClick={() => setChosen(item)}>{metricLabel[item]}</button>
            ))}
          </div>
          <div className="monthly-legend">
            <span><i className="plan" />계획</span><span><i />실적</span><span><i className="miss" />{metric === 'cost' ? '계획 초과' : '계획 미달'}</span>
          </div>
        </div>
        {hasValues ? <>
          <Plot data={data} year={year} metric={metric} month={month} onPick={setMonth} />
          <MonthDetail data={data} year={year} metric={metric} month={month} />
        </> : <p className="monthly-foot">이 지표의 승인 집계 값이 없습니다.</p>}
      </div>
    </Panel>
  )
}
