import { useState } from 'react'
import { CURRENT, YEAR } from './monthlyData'
import {
  isBad, kindsIn, metricLabel, monthLabel, num, percent, priorQuarter, series, signed, signedPercent, stats,
  summaryLines, tone, type Segment,
} from './monthlyModel'
import { ChoiceGroup } from './ui'

const periods = [{ id: 'month', label: '당월' }, { id: 'ytd', label: '누계' }] as const
type Period = (typeof periods)[number]['id']

export function Segments({ parts }: { parts: readonly Segment[] }) {
  return <>{parts.map((part, index) => typeof part === 'string' ? part : <span key={index} className={part.tone}>{part.text}</span>)}</>
}

function Headline({ scope }: { scope: string }) {
  const kinds = kindsIn(scope)
  const metric = kinds.includes('op') ? 'op' : kinds.includes('cost') ? 'cost' : 'rev'
  const now = stats(series(scope, metric), CURRENT)
  const good = isBad(metric, now.plan, now.actual) ? undefined : 'good'
  const month = monthLabel(CURRENT)
  if (metric === 'op') return <h2 className="monthly-headline">{month} 영업이익 {num(now.actual)}백만원, 계획 대비 <em className={good}>{percent(now.rate)} 달성</em></h2>
  if (metric === 'cost') return <h2 className="monthly-headline">{month} {scope} 영업비용 {num(now.actual)}백만원, <em className={good}>집행률 {percent(now.rate)}</em></h2>
  return <h2 className="monthly-headline">{month} {scope} 매출 {num(now.actual)}백만원, 계획 대비 <em className={good}>{percent(now.rate)} 달성</em></h2>
}

function KeyNumbers({ scope, period }: { scope: string; period: Period }) {
  const ytd = period === 'ytd'
  const kinds = kindsIn(scope)
  return (
    <table className="monthly-kpi">
      <thead><tr><th scope="col"><span className="sr-only">항목</span></th><th scope="col">계획</th><th scope="col">실적</th><th scope="col">계획 대비 증감</th><th scope="col" className="rate">달성률</th></tr></thead>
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
          <h3>직전 분기 대비</h3>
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
    <section className="insights-card" aria-label="월간 요약">
      <div className="insights-card-body">
        <p className="monthly-eyebrow">{YEAR}년 {month} · {scope} · 계획 대비 실적</p>
        <Headline scope={scope} />
        <div className="monthly-note">
          {summaryLines(scope).map(({ label, text }) => <p key={label}><span className="monthly-note-key">{label}</span><Segments parts={text} /></p>)}
        </div>
        <div className="monthly-controls">
          <span className="monthly-eyebrow">{period === 'ytd' ? `누계 · ${YEAR}년 1~${CURRENT + 1}월` : `당월 · ${YEAR}년 ${month}`}</span>
          <ChoiceGroup label="기간" options={periods} selected={period} onChange={setPeriod} />
        </div>
        <KeyNumbers scope={scope} period={period} />
        <p className="monthly-foot">영업비용의 달성률은 집행률(실적 ÷ 계획)입니다. 100%를 넘으면 계획보다 더 쓴 것입니다.</p>
        <Comparisons scope={scope} />
      </div>
    </section>
  )
}
