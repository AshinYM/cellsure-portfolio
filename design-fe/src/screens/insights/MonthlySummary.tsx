import { useState } from 'react'
import { CURRENT, YEAR } from './monthlyData'
import {
  isBad, kindsIn, metricLabel, monthLabel, num, percent, priorQuarter, rateName, scopeLabel, series, signed, signedPercent, stats,
  summaryLines, tone, type Segment,
} from './monthlyModel'
import { ChoiceGroup, Unit } from './ui'

const periods = [{ id: 'month', label: '당월' }, { id: 'ytd', label: '누계' }] as const
type Period = (typeof periods)[number]['id']

export function Segments({ parts }: { parts: readonly Segment[] }) {
  return <>{parts.map((part, index) => typeof part === 'string' ? part : <span key={index} className={part.tone}>{part.text}</span>)}</>
}

function SummaryMetrics({ scope, period }: { scope: string; period: Period }) {
  const kinds = kindsIn(scope)
  const metric = kinds.includes('op') ? 'op' : kinds.includes('cost') ? 'cost' : 'rev'
  const now = stats(series(scope, metric), CURRENT)
  const ytd = period === 'ytd'
  const plan = ytd ? now.ytdPlan : now.plan
  const actual = ytd ? now.ytdActual : now.actual
  const shade = tone(isBad(metric, plan, actual))
  const label = metricLabel[metric]
  return (
    <dl className="monthly-primary-metrics" aria-label={`${label} 계획 대비 실적`}>
      <div className="monthly-primary-actual"><dt>{label} 실적</dt><dd>{num(actual)}</dd></div>
      <div><dt>{label} 계획</dt><dd>{num(plan)}</dd></div>
      <div><dt>계획 대비 증감</dt><dd className={shade}>{signed(actual - plan)}</dd></div>
      <div><dt>{rateName(metric)}</dt><dd className={shade}>{percent(ytd ? now.ytdRate : now.rate)}</dd></div>
    </dl>
  )
}

function KeyNumbers({ scope, period }: { scope: string; period: Period }) {
  const ytd = period === 'ytd'
  const kinds = kindsIn(scope)
  return (
    <table className="monthly-kpi">
      <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">계획</th><th scope="col">실적</th><th scope="col">계획 대비 증감</th><th scope="col" className="rate">달성률 · 집행률</th></tr></thead>
      <tbody>
        {kinds.map(metric => {
          const now = stats(series(scope, metric), CURRENT)
          const plan = ytd ? now.ytdPlan : now.plan
          const actual = ytd ? now.ytdActual : now.actual
          const shade = tone(isBad(metric, plan, actual))
          return (
            <tr key={metric}>
              <th scope="row">{metricLabel[metric]}</th>
              <td>{num(plan)}</td><td>{num(actual)}</td>
              <td className={shade}>{signed(actual - plan)}</td>
              <td className={`rate ${shade}`}>{percent(actual / plan * 100)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function Comparisons({ scope }: { scope: string }) {
  const kinds = kindsIn(scope)
  const quarter = priorQuarter(scope)
  return (
    <div className="monthly-side">
      <section className="monthly-side-box" aria-label="전년 동기 대비">
        <h3>전년 동기 대비</h3>
        <table>
          <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">당월</th><th scope="col">누계</th></tr></thead>
          <tbody>{kinds.map(metric => {
            const now = stats(series(scope, metric), CURRENT)
            return <tr key={metric}><th scope="row">{metricLabel[metric]}</th><td>{signedPercent(now.yoy)}</td><td>{signedPercent(now.ytdYoy)}</td></tr>
          })}</tbody>
        </table>
        <p>{YEAR - 1}년 같은 기간 실적과 비교</p>
      </section>
      {quarter && (
        <section className="monthly-side-box" aria-label="직전 분기 대비">
          <div className="monthly-controls"><h3>직전 분기 대비</h3><Unit /></div>
          <table>
            <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">3분기</th><th scope="col">2분기 대비</th></tr></thead>
            <tbody>{quarter.map(({ metric, actual, change }) => <tr key={metric}><th scope="row">{metricLabel[metric]}</th><td>{num(actual)}</td><td>{signedPercent(change)}</td></tr>)}</tbody>
          </table>
          <p>{monthLabel(CURRENT)}은 4분기 첫 달이라 함께 표시</p>
        </section>
      )}
    </div>
  )
}

export function MonthlySummary({ scope }: { scope: string }) {
  const [period, setPeriod] = useState<Period>('month')
  const month = monthLabel(CURRENT)
  return (
    <section className="insights-card monthly-summary" aria-label="월간 요약">
      <div className="insights-card-body">
        <div className="monthly-summary-head">
          <div>
            <h2>월간 실적 요약</h2>
            <p>{scopeLabel(scope)} · {period === 'ytd' ? `누계 · ${YEAR}년 1~${CURRENT + 1}월` : `당월 · ${YEAR}년 ${month}`}</p>
          </div>
          <div className="monthly-summary-tools">
            <ChoiceGroup label="기간" options={periods} selected={period} onChange={setPeriod} />
            <Unit />
          </div>
        </div>
        <SummaryMetrics scope={scope} period={period} />
        <details className="monthly-summary-detail">
          <summary>지표별 실적과 기간 비교</summary>
          <div className="insights-scroll"><KeyNumbers scope={scope} period={period} /></div>
          <p className="monthly-foot">영업비용의 집행률이 100%를 넘으면 계획보다 더 쓴 것입니다.</p>
          <Comparisons scope={scope} />
          <div className="monthly-note">
            {summaryLines(scope).map(({ label, text }) => <p key={label}><span className="monthly-note-key">{label}</span><Segments parts={text} /></p>)}
          </div>
        </details>
      </div>
    </section>
  )
}
