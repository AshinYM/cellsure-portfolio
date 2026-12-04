import { useState } from 'react'
import { deltaTone, formatAmount, formatDelta } from '../../domain/format'
import { CURRENT, YEAR, type Metric } from './monthlyData'
import {
  isBad, kindsIn, metricLabel, monthLabel, priorQuarter, rateName, reportMetrics,
  reportStats, sampleReportSeries, scopeLabel, showRate, sumComplete, summaryLines, tone, type ReportSeries, type Segment,
} from './monthlyModel'
import type { TrendSource } from './MonthlyTrend'
import { ChoiceGroup, Unit } from './ui'

const periods = [{ id: 'month', label: '당월' }, { id: 'ytd', label: '누계' }] as const
type Period = (typeof periods)[number]['id']
type SummaryRow = { metric: Metric; series: ReportSeries; now: ReturnType<typeof reportStats> }
type Note = { label: string; text: Segment[] }

export function Segments({ parts }: { parts: readonly Segment[] }) {
  return <>{parts.map((part, index) => typeof part === 'string' ? part : <span key={index} className={part.tone}>{part.text}</span>)}</>
}

function periodAmounts({ metric, now }: SummaryRow, period: Period) {
  const plan = period === 'ytd' ? now.ytdPlan : now.plan
  const actual = period === 'ytd' ? now.ytdActual : now.actual
  const diff = period === 'ytd' ? now.ytdDiff : now.diff
  const rate = period === 'ytd' ? now.ytdRate : now.rate
  const shade = diff === null ? '' : tone(isBad(metric, 0, Number(diff)))
  return { plan, actual, diff, rate, shade }
}

function SummaryMetrics({ row, period }: { row: SummaryRow; period: Period }) {
  const { plan, actual, diff, rate, shade } = periodAmounts(row, period)
  const label = metricLabel[row.metric]
  return (
    <dl className="monthly-primary-metrics" aria-label={`${label} 계획 대비 실적`}>
      <div className="monthly-primary-actual"><dt>{label} 실적</dt><dd>{formatAmount(actual)}</dd></div>
      <div><dt>{label} 계획</dt><dd>{formatAmount(plan)}</dd></div>
      <div><dt>계획 대비 증감</dt><dd className={shade}>{formatDelta(diff)}</dd></div>
      <div><dt>{rateName(row.metric)}</dt><dd className={shade}>{showRate(rate)}</dd></div>
    </dl>
  )
}

/** 증감 열은 좋고 나쁨이 아니라 부호로 색을 정한다: △(음수)는 빨강, 양수는 초록. */
const signTone = { up: 'gain', down: 'loss', flat: '' } as const

function KeyNumbers({ rows, period }: { rows: SummaryRow[]; period: Period }) {
  return (
    <div className="insights-scroll">
      <table className="monthly-kpi" aria-label="지표별 계획 대비 실적">
        <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">계획</th><th scope="col">실적</th><th scope="col">계획 대비 증감</th><th scope="col" className="rate">달성률 · 집행률</th></tr></thead>
        <tbody>
          {rows.map(row => {
            const { plan, actual, diff, rate, shade } = periodAmounts(row, period)
            return (
              <tr key={row.metric}>
                <th scope="row">{metricLabel[row.metric]}</th>
                <td>{formatAmount(plan)}</td><td>{formatAmount(actual)}</td>
                <td className={signTone[deltaTone(diff)]}>{formatDelta(diff)}</td>
                <td className={`rate ${shade}`}>{showRate(rate)}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

function Comparisons({ scope, rows, year, month }: { scope: string; rows: SummaryRow[]; year: number; month: number }) {
  const showPrior = rows.every(row => sumComplete(row.series.priors.slice(0, month + 1), month + 1) !== null)
  const quarter = priorQuarter(scope, month, rows)
  if (!showPrior && !quarter) return null
  return (
    <div className="monthly-side">
      {showPrior && <section className="monthly-side-box" aria-label="전년 동기 대비">
        <h3>전년 동기 대비</h3>
        <table>
          <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">당월</th><th scope="col">누계</th></tr></thead>
          <tbody>{rows.map(({ metric, now }) => (
            <tr key={metric}><th scope="row">{metricLabel[metric]}</th><td>{showRate(now.yoy, true)}</td><td>{showRate(now.ytdYoy, true)}</td></tr>
          ))}</tbody>
        </table>
        <p>{year - 1}년 같은 기간 실적과 비교</p>
      </section>}
      {quarter && (
        <section className="monthly-side-box" aria-label="직전 분기 대비">
          <div className="monthly-controls"><h3>직전 분기 대비</h3><Unit /></div>
          <table>
            <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">{quarter.quarter}분기</th><th scope="col">{quarter.quarter - 1}분기 대비</th></tr></thead>
            <tbody>{quarter.rows.map(({ metric, actual, change }) => <tr key={metric}><th scope="row">{metricLabel[metric]}</th><td>{formatAmount(actual)}</td><td>{showRate(change, true)}</td></tr>)}</tbody>
          </table>
          <p>{year}년 완결 분기 실적 비교</p>
        </section>
      )}
    </div>
  )
}

function SummaryNotes({ items }: { items: Note[] }) {
  if (!items.length) return null
  return (
    <div className="monthly-note" role="group" aria-label="월간 원인 요약">
      {items.map(({ label, text }) => <p key={label}><span className="monthly-note-key">{label}</span><Segments parts={text} /></p>)}
    </div>
  )
}

export function MonthlySummary({ scope, source, notes = [] }: { scope: string; source?: TrendSource; notes?: Note[] }) {
  const [period, setPeriod] = useState<Period>('month')
  const last = source?.last ?? CURRENT
  const year = source?.year ?? YEAR
  const month = monthLabel(last)
  const rows = (source ? reportMetrics : kindsIn(scope)).map(metric => {
    const data = source?.series[metric] ?? sampleReportSeries(scope, metric)
    return { metric, series: data, now: reportStats(data, last) }
  })
  const primary = rows.find(row => row.metric === 'op') ?? rows[0]
  const { actual, rate } = primary.now
  const scopePeriod = period === 'ytd' ? `누계 · ${year}년 1~${last + 1}월` : `당월 · ${year}년 ${month}`
  const headline = actual === null ? `${month} 영업이익 집계 대기`
    : `${month} 영업이익 ${formatAmount(actual)}${rate === null ? '' : `, 계획 대비 ${showRate(rate)} 달성`}`
  const table = <>
    <KeyNumbers rows={rows} period={period} />
    {rows.some(row => row.metric === 'cost') && <p className="monthly-foot">영업비용의 집행률이 100%를 넘으면 계획보다 더 쓴 것입니다.</p>}
    <Comparisons scope={scope} rows={rows} year={year} month={last} />
  </>
  return (
    <section className="insights-card monthly-summary" aria-label="월간 요약">
      <div className="insights-card-body">
        <div className="monthly-summary-head">
          <div>
            <h2>{source ? headline : '월간 실적 요약'}</h2>
            <p>{scopeLabel(scope)} · {scopePeriod}{source && ' · 승인 집계 기준(별도)'}</p>
          </div>
          <div className="monthly-summary-tools">
            <ChoiceGroup label="기간" options={periods} selected={period} onChange={setPeriod} />
            <Unit />
          </div>
        </div>
        {source ? <>
          <SummaryNotes items={notes} />
          {notes.length > 0 && <p className="monthly-foot">원인 요약은 미승인 최신 제출본 갭을 포함할 수 있습니다.</p>}
          {table}
        </> : <>
          <SummaryMetrics row={primary} period={period} />
          <details className="monthly-summary-detail">
            <summary>지표별 실적과 기간 비교</summary>
            {table}
            <SummaryNotes items={summaryLines(scope)} />
          </details>
        </>}
      </div>
    </section>
  )
}
