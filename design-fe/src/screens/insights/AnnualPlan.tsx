import { useState } from 'react'
import { annualExamples } from './annualData'
import { ChoiceGroup, Panel, amount, delta } from './ui'

type Sample = (typeof annualExamples)[number]
const forecastTicks = [[0, '25.11'], [5, '26.04'], [11, '26.10'], [12, '27.01'], [17, '27.06'], [23, '27.12']] as const

const outsideBand = (sample: Sample, value: number, index: number) => Math.abs(value - sample.baseline[index]) > sample.halfBand

function Forecast({ sample }: { sample: Sample }) {
  const max = Math.max(...sample.past, ...sample.submitted, ...sample.baseline) + sample.halfBand
  const x = (index: number) => 30 + index * 37
  const y = (value: number) => 170 - value / max * 124
  const series = (values: readonly number[], start: number) => values.map((value, i) => `${x(start + i)},${y(value)}`)
  const band = [
    ...series(sample.baseline.map((value) => value + sample.halfBand), 12),
    ...series(sample.baseline.map((value) => value - sample.halfBand), 12).reverse(),
  ].join(' ')
  return (
    <Panel title="과거 실적과 차년도 제출 계획" subtitle={sample.model}>
      <div className="insights-card-body">
        <div className="insights-chart-key"><span className="key-actual">과거 실적</span><span className="key-plan">통계 기준선</span><span className="key-band">참고 범위</span><span className="key-submitted">제출 계획</span></div>
        <div className="insights-scroll" role="region" aria-label="과거 실적과 차년도 제출 계획 그래프" tabIndex={0}>
          <svg className="insights-plot" viewBox="0 0 910 206" role="img" aria-label={`${sample.account} 과거 확정 실적과 차년도 통계 기준선, 참고 범위 및 제출 계획`}>
            <line x1="20" x2="895" y1="170" y2="170" className="insights-gridline" />
            <line x1={x(11.5)} x2={x(11.5)} y1="16" y2="170" className="insights-plan-line" />
            <polygon points={band} className="insights-band" />
            <polyline points={series(sample.past, 0).join(' ')} className="insights-actual-line" />
            <polyline points={series(sample.baseline, 12).join(' ')} className="insights-plan-line" />
            {sample.submitted.map((value, i) => {
              const px = x(12 + i)
              const py = y(value)
              const outside = outsideBand(sample, value, i)
              return <rect key={i} x={px - 3} y={py - 3} width="6" height="6" transform={`rotate(45 ${px} ${py})`} className={outside ? 'insights-plan-point outside' : 'insights-plan-point'} />
            })}
            {forecastTicks.map(([i, label]) => <text key={i} x={x(i)} y="191" textAnchor="middle" className="num">{label}</text>)}
          </svg>
        </div>
      </div>
    </Panel>
  )
}

function Normalization({ sample, normalized, next }: {
  sample: Sample; normalized: number; next: number
}) {
  const [oneOff, timing, yearEnd, workdays] = sample.adjustments
  const bars = [
    { label: '명목 실적', start: 0, end: sample.actual, value: amount(sample.actual) },
    { label: '일회성', start: sample.actual, end: sample.actual + oneOff, value: delta(oneOff) },
    { label: '시점차', start: sample.actual + oneOff, end: sample.actual + oneOff + timing, value: delta(timing) },
    { label: '연말 집중', start: sample.actual + oneOff + timing, end: normalized, value: delta(yearEnd) },
    { label: '정상화 실적', start: 0, end: normalized, value: amount(normalized) },
    { label: '영업일 보정', start: normalized, end: next, value: delta(workdays) },
    { label: '차년도 기준선', start: 0, end: next, value: amount(next) },
  ]
  const y = (n: number) => 151 - n / sample.actual * 103
  return (
    <Panel title="정상화 경상 실적 산출 과정" unit>
      <div className="insights-card-body insights-scroll" role="region" aria-label="정상화 실적 산출 그래프" tabIndex={0}>
        <svg className="insights-plot insights-waterfall" viewBox="0 0 820 184" role="group" aria-label="기준선 산출 단계와 금액">
          <line x1="15" y1="151" x2="805" y2="151" className="insights-gridline" />
          {bars.map(({ label, start, end, value }, i) => {
            const x = 64 + i * 115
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

export function AnnualPlan() {
  const [id, setId] = useState<Sample['id']>('maintenance')
  const sample = annualExamples.find((item) => item.id === id) ?? annualExamples[0]
  const outliers = sample.submitted.filter((value, index) => outsideBand(sample, value, index)).length
  const [oneOff, timing, yearEnd, workdays] = sample.adjustments
  const normalized = sample.actual + oneOff + timing + yearEnd
  return (
    <>
      <ChoiceGroup label="차년도 계획 사례" options={annualExamples} selected={id} onChange={setId} />
      <Panel title={sample.action} subtitle={sample.account} unit>
        <div className="insights-card-body">
          <p>제출 계획 12개월 중 기준 범위 이탈 <strong>{outliers}개월</strong> · 정상화 경상 실적 <strong className="num">{amount(normalized)}</strong></p>
          <p className="insights-note">{sample.advice}</p>
        </div>
      </Panel>
      <Forecast sample={sample} />
      <Normalization sample={sample} normalized={normalized} next={normalized + workdays} />
      <Panel title="제언 근거">
        <ul className="insights-list insights-card-body">{sample.evidence.map((source) => <li key={source}>{source}</li>)}</ul>
      </Panel>
    </>
  )
}
