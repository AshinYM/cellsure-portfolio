import { useState } from 'react'
import { formatMonthLong } from '../../domain/format'
import { annualPeriod, annualReviews, type AnnualReview } from './annualData'
import { AnnualForecast, demoForecast } from './AnnualForecast'
import { LiveAnnualPlan } from './LiveAnnualPlan'
import { Metrics, Panel, amount, delta } from './ui'
import './annualPlan.css'

function Normalization({ review }: {
  review: AnnualReview
}) {
  const { sample, historicalActual } = review
  const { oneOff, timing, workdays } = sample.adjustments
  const normalized = historicalActual + oneOff + timing
  const next = normalized + workdays
  const bars = [
    { label: '명목 실적', start: 0, end: historicalActual, value: amount(historicalActual) },
    { label: '일회성', start: historicalActual, end: historicalActual + oneOff, value: delta(oneOff) },
    { label: '시점차', start: historicalActual + oneOff, end: normalized, value: delta(timing) },
    { label: '정상화 실적', start: 0, end: normalized, value: amount(normalized) },
    { label: '영업일 보정', start: normalized, end: next, value: delta(workdays) },
    { label: '보정 실적', start: 0, end: next, value: amount(next) },
  ]
  const y = (n: number) => 151 - n / historicalActual * 103
  return (
    <Panel title="정상화 경상 실적 산출 과정" unit>
      <div className="insights-card-body insights-scroll" role="region" aria-label="정상화 실적 산출 그래프" tabIndex={0}>
        <svg className="insights-plot insights-waterfall" viewBox="0 0 820 184" role="group" aria-label="경상 실적 보정 단계와 금액">
          <line x1="15" y1="151" x2="805" y2="151" className="insights-gridline" />
          {bars.map(({ label, start, end, value }, i) => {
            const x = 83 + i * 130
            const top = y(Math.max(start, end))
            return (
              <g key={label} role="group" aria-label={`${label} ${value}`}>
                <rect x={x - 29} y={top} width="58" height={Math.max(2, Math.abs(y(start) - y(end)))} rx="3" className={start ? 'insights-waterfall-adjust' : 'insights-waterfall-total'} />
                <text x={x} y={top - 9} className="num" textAnchor="middle">{value}</text>
                <text x={x} y="173" textAnchor="middle">{label}</text>
              </g>
            )
          })}
        </svg>
      </div>
    </Panel>
  )
}

function ReviewQueue({ review, onSelect }: {
  review: AnnualReview
  onSelect: (review: AnnualReview) => void
}) {
  return (
    <Panel title="차년도 계획 검토 우선순위" subtitle="월별 제출액과 기준선 차이의 절댓값 합계가 큰 순서입니다." unit>
      <div className="insights-scroll annual-review-scroll" role="region" aria-label="조직·계정별 검토 목록" tabIndex={0}>
        <table className="annual-review-table">
          <thead>
            <tr>
              <th scope="col">조직 · 계정</th>
              <th scope="col">기준선</th>
              <th scope="col">제출 계획</th>
              <th scope="col">연간 차이</th>
              <th scope="col">참고 범위 이탈</th>
              <th scope="col">검토 내용</th>
            </tr>
          </thead>
          <tbody>
            {annualReviews.map((item) => (
              <tr key={item.sample.id} className={item === review ? 'is-selected' : undefined}>
                <th scope="row">
                  <button type="button" className="annual-review-select" aria-pressed={item === review} onClick={() => onSelect(item)}>
                    {item.sample.org} · {item.sample.account}
                  </button>
                </th>
                <td className="num">{amount(item.baseline)}</td>
                <td className="num">{amount(item.submitted)}</td>
                <td className="num">{delta(item.planDifference)}</td>
                <td>하회 {item.belowRange}개월 · 상회 {item.aboveRange}개월</td>
                <td>{item.sample.action}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

function Recommendation({ review }: { review: AnnualReview }) {
  const { sample, historicalActual, historicalPlan, historicalDifference, historicalOverMonths } = review
  const period = `${formatMonthLong(annualPeriod.actualStart)} ~ ${formatMonthLong(annualPeriod.actualEnd)}`
  return (
    <Panel title="계획 반영 제안" subtitle={`${sample.org} · ${sample.account} | 검토 기간 ${period}`} unit>
      <div className="insights-card-body annual-recommendation">
        <Metrics items={[
          { label: '최근 12개월 계획', value: amount(historicalPlan) },
          { label: '최근 12개월 실적', value: amount(historicalActual) },
          { label: '계획 대비', value: delta(historicalDifference) },
          { label: '계획 초과 집행', value: `${historicalOverMonths} / ${sample.past.length}개월` },
        ]} />
        <dl className="annual-review-notes">
          <div><dt>반복·집중 원인</dt><dd>{sample.cause}</dd></div>
          <div><dt>차년도 반영 항목</dt><dd>{sample.advice}</dd></div>
        </dl>
        <details className="insights-source">
          <summary>소명 근거 {sample.evidence.length}건</summary>
          <ul className="insights-list">
            {sample.evidence.map((source) => (
              <li key={source.id}>{formatMonthLong(source.month)} · {source.id} · {source.detail}</li>
            ))}
          </ul>
        </details>
      </div>
    </Panel>
  )
}

function AnnualDemo() {
  const [review, setReview] = useState(annualReviews[0])
  return (
    <>
      <ReviewQueue review={review} onSelect={setReview} />
      <Recommendation review={review} />
      <AnnualForecast key={review.sample.id} data={demoForecast(review.sample)} />
      <details className="annual-normalization">
        <summary>경상 실적 보정과 월별 배분 참고</summary>
        <Normalization review={review} />
        <p>월별 배분을 검토할 때 차년도 영업일수와 설·추석 시점의 차이를 함께 확인하세요.</p>
      </details>
    </>
  )
}


export function AnnualPlan() {
  const [demo, setDemo] = useState(false)
  return (
    <>
      <div className="insights-view-head">
        <span className="chip">{demo ? '합성 데이터 · 2027년 제출 계획 예시' : '원장 데이터'}</span>
        <button type="button" className="btn" onClick={() => setDemo(!demo)}>{demo ? '원장 데이터 보기' : '합성 예시 보기'}</button>
      </div>
      {demo ? <AnnualDemo /> : <LiveAnnualPlan />}
    </>
  )
}
