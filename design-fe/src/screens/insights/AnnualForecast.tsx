import { useState, type KeyboardEvent } from 'react'
import { amountDifference, formatAmount, formatDelta, formatMonthLong, NEGATIVE_SIGN } from '../../domain/format'
import { Metrics, Panel } from './ui'
import type { AnnualInsightAccount } from '../../api/annualInsights'
import './annualForecast.css'

type ActualPoint = { month: string; value: string | null; pastPlan: string | null }
type PlanPoint = { month: string; value: string | null; baseline: string | null; low: string | null; high: string | null }
export type ForecastData = { org: string; account: string; model?: string; actual: ActualPoint[]; plan: PlanPoint[] }

export const monthInYear = (year: number, index: number) => `${year}-${String(index + 1).padStart(2, '0')}`

const BASELINE_LABEL: Record<AnnualInsightAccount['baseline_status'], string> = {
  PLAN_INCOMPLETE: '차년도 월별 계획이 아직 모두 제출되지 않았습니다.',
  HISTORY_UNALIGNED: '차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.',
  HISTORY_INCOMPLETE: '기준선을 계산하려면 확정 실적이 최소 6개월 연속으로 필요합니다.',
  READY: '통계 기준선과 80% 예측 범위는 계획 검토 참고값입니다.',
}

/** 연간 인사이트 응답 한 계정을 그래프 자료로 바꾼다(Agent 연간 리포트가 쓴다). */
export function forecastFor(account: AnnualInsightAccount, year: number): ForecastData {
  const submitted = new Map(account.submitted.map(({ month, amount }) => [month, amount]))
  const baseline = new Map(account.baseline?.months.map((month) => [month.year_month, month]))
  return {
    org: account.org_name, account: account.account_name, model: BASELINE_LABEL[account.baseline_status],
    actual: account.history.map(({ month, plan, actual }) => ({ month, value: actual, pastPlan: plan })),
    plan: Array.from({ length: 12 }, (_, index) => {
      const month = monthInYear(year, index)
      const basis = baseline.get(month)
      return { month, value: submitted.get(month) ?? null, baseline: basis?.baseline ?? null, low: basis?.lo80 ?? null, high: basis?.hi80 ?? null }
    }),
  }
}

const plot = { left: 101, right: 976, top: 46, bottom: 243 }
const monthIndex = (month: string) => Number(month.slice(0, 4)) * 12 + Number(month.slice(5)) - 1

function forecastMonths(data: ForecastData) {
  const first = monthIndex(data.actual[0].month)
  const planStart = monthIndex(data.plan[0].month) - first
  const slots = monthIndex(data.plan.at(-1)!.month) - first + 1
  const actual = data.actual.map((point) => ({
    ...point, kind: 'actual' as const, slot: monthIndex(point.month) - first,
  }))
  const plan = data.plan.map((point) => {
    const { value, low, high } = point
    const status = value === null || low === null || high === null ? null : amountDifference(value, low)!.startsWith('-') ? 'below' : amountDifference(high, value)!.startsWith('-') ? 'above' : 'within'
    return { ...point, kind: 'plan' as const, status, slot: monthIndex(point.month) - first }
  })
  return { actual, plan, all: [...actual, ...plan], planStart, width: (plot.right - plot.left) / slots }
}

type Periods = ReturnType<typeof forecastMonths>
type Month = Periods['all'][number]
type PlanMonth = Periods['plan'][number]
const boundary = (slot: number, width: number) => plot.left + slot * width
const x = (slot: number, width: number) => boundary(slot + 0.5, width)

function chartScale({ actual, plan }: Periods) {
  const values = [...actual.flatMap(({ value, pastPlan }) => [value, pastPlan]), ...plan.flatMap(({ value, baseline, low, high }) => [value, baseline, low, high])]
    .filter((value): value is string => value !== null).map(Number)
  const max = Math.max(0, ...values)
  const min = Math.min(...values, max)
  const floor = min < max / 2 ? Math.min(0, min) : min - (max - min) * 0.15
  const target = Math.max(1, (max - floor) / 4)
  const magnitude = 10 ** Math.floor(Math.log10(target))
  const step = ([1, 2, 2.5, 5, 10].find((n) => n * magnitude >= target) ?? 10) * magnitude
  const start = Math.floor(floor / step) * step
  const end = Math.max(start + step, Math.ceil(max / step) * step)
  const ticks = Array.from({ length: Math.round((end - start) / step) + 1 }, (_, index) => start + index * step)
  return { start, ticks, y: (value: string) => plot.bottom - (Number(value) - start) / (end - start) * (plot.bottom - plot.top) }
}

function ChartAxes({ periods, scale }: { periods: Periods; scale: ReturnType<typeof chartScale> }) {
  const { actual, all, planStart, width } = periods
  const lastActual = actual.at(-1)!
  const gapStart = lastActual.slot + 1
  const gap = planStart - gapStart
  const gapCenter = boundary(gapStart + gap / 2, width)
  const [year, lastMonth] = lastActual.month.split('-').map(Number)
  return (
    <g className="forecast-axes" aria-hidden="true">
      <rect className="forecast-plan-field" x={boundary(planStart, width)} y={plot.top} width={plot.right - boundary(planStart, width)} height={plot.bottom - plot.top} />
      {gap > 0 && <rect className="forecast-missing-field" x={boundary(gapStart, width)} y={plot.top} width={gap * width} height={plot.bottom - plot.top} />}
      <text className="forecast-period-label" x={plot.left + 8} y="27">확정 실적</text>
      <text className="forecast-period-label" x={boundary(planStart, width) + 8} y="27">차년도 계획</text>
      {scale.ticks.map((value) => (
        <g key={value}>
          <line className="forecast-gridline" x1={plot.left} x2={plot.right} y1={scale.y(String(value))} y2={scale.y(String(value))} />
          <text x={plot.left - 10} y={scale.y(String(value)) + 4} textAnchor="end" className="num">{formatAmount(String(value))}</text>
        </g>
      ))}
      <path className="forecast-period-divider" d={`M${boundary(gapStart, width)} ${plot.top}V${plot.bottom} M${boundary(planStart, width)} ${plot.top}V${plot.bottom}`} />
      {all.filter(({ month, slot }) => slot === 0 || slot === lastActual.slot || [1, 4, 7, 10, 12].includes(Number(month.slice(5)))).map(({ slot, month }) => (
        <text key={month} x={x(slot, width)} y="266" textAnchor="middle" className="num">{month.slice(2).replace('-', '.')}</text>
      ))}
      {gap > 1 && <text className="forecast-missing-label" x={gapCenter} y="134" textAnchor="middle">
        <tspan x={gapCenter}>{`${year}.${String(lastMonth + 1).padStart(2, '0')}–12`}</tspan>
        <tspan x={gapCenter} dy="16">실적 미표시</tspan>
      </text>}
    </g>
  )
}

function linePath<T extends Month>(months: T[], amountOf: (month: T) => string | null, width: number, y: (value: string) => number) {
  let previous = false
  return months.map((month) => {
    const amount = amountOf(month)
    const point = amount === null ? '' : `${x(month.slot, width)},${y(amount)}`
    const segment = !point ? '' : previous ? `L${point}` : `M${point}L${point}`
    previous = amount !== null
    return segment
  }).join(' ')
}

function ChartSeries({ periods, y }: { periods: Periods; y: (value: string) => number }) {
  const { actual, plan, width } = periods
  const cover = plan.every(({ low, high }) => low !== null && high !== null)
  const band = cover ? [...plan.map(({ slot, high }) => `${x(slot, width)},${y(high!)}`),
    ...plan.toReversed().map(({ slot, low }) => `${x(slot, width)},${y(low!)}`)].join(' ') : null
  return (
    <g aria-hidden="true">
      {band && <polygon className="forecast-band" points={band} />}
      <path className="forecast-line forecast-past-plan" d={linePath(actual, ({ pastPlan }) => pastPlan, width, y)} />
      <path className="forecast-line forecast-actual" d={linePath(actual, ({ value }) => value, width, y)} />
      <path className="forecast-line forecast-baseline" d={linePath(plan, ({ baseline }) => baseline, width, y)} />
      <path className="forecast-line forecast-submitted" d={linePath(plan, ({ value }) => value, width, y)} />
    </g>
  )
}

function ChartMonth({ month, index, selected, width, y, onSelect, onKeyDown }: {
  month: Month
  index: number
  selected: boolean
  width: number
  y: (value: string) => number
  onSelect: () => void
  onKeyDown: (event: KeyboardEvent<SVGGElement>) => void
}) {
  const px = x(month.slot, width)
  const compared = month.kind === 'plan' ? month.baseline : month.pastPlan
  const title = month.kind === 'actual' ? '확정 실적' : '제출 계획'
  const outside = month.kind === 'plan' && (month.status === 'above' || month.status === 'below')
  return (
    <g className="forecast-month" role="button" tabIndex={selected ? 0 : -1}
      aria-label={`${formatMonthLong(month.month)} ${title}`} aria-pressed={selected} data-month-index={index}
      onClick={onSelect} onFocus={onSelect} onKeyDown={onKeyDown}>
      <title>{formatMonthLong(month.month)} {title} {formatAmount(month.value)}</title>
      <rect className="forecast-hit" x={boundary(month.slot, width)} y={plot.top} width={width} height={plot.bottom - plot.top + 29} rx="2" />
      {selected && <line className="forecast-crosshair" x1={px} x2={px} y1={plot.top} y2={plot.bottom} />}
      {selected && compared !== null && <circle className="forecast-point-baseline" cx={px} cy={y(compared)} r="4" />}
      {(selected || outside) && month.value !== null && <circle className={outside ? 'forecast-point-outside' : `forecast-point-${month.kind}`} cx={px} cy={y(month.value)} r={selected ? 5 : 3.5} />}
    </g>
  )
}

function planGapRate(difference: string, baseline: string | null) {
  const base = BigInt(baseline ?? '0')
  if (base === 0n) return ''
  const gap = BigInt(difference)
  const denominator = base < 0n ? -base : base
  const magnitude = gap < 0n ? -gap : gap
  const tenths = (magnitude * 1000n + denominator / 2n) / denominator
  const sign = tenths === 0n ? '' : gap < 0n ? NEGATIVE_SIGN : '+'
  return ` (${sign}${tenths / 10n}.${tenths % 10n}%)`
}

function PlannedMonthMetrics({ month }: { month: PlanMonth }) {
  const difference = amountDifference(month.value, month.baseline)
  return <Metrics items={[
    { label: '제출 계획', value: formatAmount(month.value) },
    { label: '통계 기준선', value: formatAmount(month.baseline) },
    { label: '기준선 대비', value: difference === null ? formatAmount(null) : formatDelta(difference) + planGapRate(difference, month.baseline), tone: month.status === 'above' || month.status === 'below' ? 'insights-loss' : '' },
    { label: '참고 범위', value: month.low === null || month.high === null ? formatAmount(null) : `${formatAmount(month.low)} ~ ${formatAmount(month.high)}` },
  ]} />
}

function ForecastDetail({ month }: { month: Month }) {
  const plan = month.kind === 'plan' ? month : null
  const label = plan ? (plan.status ? { above: '참고 범위 상회', below: '참고 범위 하회', within: '참고 범위 이내' }[plan.status] : '비교 기준 없음') : (month.value === null ? '실적 미집계' : '확정 실적')
  return (
    <section className="insights-detail forecast-detail" aria-label="선택한 월 상세" aria-live="polite">
      <div className="forecast-detail-title">
        <h3>{formatMonthLong(month.month)}</h3>
        <span className="status" data-tone={plan?.status === 'below' || plan?.status === 'above' ? 'rejected' : 'muted'}>{label}</span>
      </div>
      {month.kind === 'plan' ? <PlannedMonthMetrics month={month} /> : <Metrics items={[
        { label: '확정 실적', value: formatAmount(month.value) },
        { label: '당시 계획', value: formatAmount(month.pastPlan) },
        { label: '계획 대비', value: formatDelta(amountDifference(month.value, month.pastPlan)) },
      ]} />}
    </section>
  )
}

export function AnnualForecast({ data, readOnly = false }: { data: ForecastData; readOnly?: boolean }) {
  const periods = forecastMonths(data)
  const firstPlan = periods.plan.findIndex((point) => point.value !== null || point.baseline !== null)
  const [selectedIndex, setSelectedIndex] = useState(firstPlan >= 0 ? periods.actual.length + firstPlan : Math.max(0, periods.actual.findLastIndex((point) => point.value !== null || point.pastPlan !== null)))
  const scale = chartScale(periods)

  function moveMonth(event: KeyboardEvent<SVGGElement>, index: number) {
    const last = periods.all.length - 1
    const next = { ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(last, index + 1), Home: 0, End: last }[event.key]
    if (next === undefined) return
    event.preventDefault()
    setSelectedIndex(next)
    event.currentTarget.parentElement?.querySelector<SVGGElement>(`[data-month-index="${next}"]`)?.focus()
  }

  return (
    <Panel title="과거 실적과 차년도 제출 계획" subtitle={data.model} unit>
      <div className="insights-card-body forecast-body">
        <div className="forecast-key">
          <span>확정 실적</span><span className="key-past-plan">당시 계획</span><span className="key-baseline">통계 기준선</span>
          <span className="key-submitted">제출 계획</span><span className="key-band">참고 범위</span>
          {!readOnly && <span className="key-outside">범위 이탈</span>}
        </div>
        <div className="insights-scroll forecast-scroll" role="region" aria-label="과거 실적과 차년도 제출 계획 그래프" tabIndex={readOnly ? undefined : 0}>
          <svg className="forecast-plot" viewBox="0 0 1000 280" role={readOnly ? "img" : "group"} aria-label={`${data.org} ${data.account} 월별 추세.${readOnly ? '' : ' 월을 선택하면 상세 금액을 볼 수 있습니다.'}`}>
            <ChartAxes periods={periods} scale={scale} />
            <ChartSeries periods={periods} y={scale.y} />
            {!readOnly && periods.all.map((month, index) => (
              <ChartMonth key={month.month} month={month} index={index} selected={index === selectedIndex} width={periods.width}
                y={scale.y} onSelect={() => setSelectedIndex(index)} onKeyDown={(event) => moveMonth(event, index)} />
            ))}
          </svg>
        </div>
        {scale.start > 0 && <p className="forecast-axis-note">세로축은 {formatAmount(String(scale.start))}부터 표시합니다.</p>}
        {!readOnly && <ForecastDetail month={periods.all[selectedIndex]} />}
      </div>
    </Panel>
  )
}
