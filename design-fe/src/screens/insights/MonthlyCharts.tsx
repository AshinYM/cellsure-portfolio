import { useState, type ReactNode } from 'react'
import { formatDeltaRate, formatMonthLong } from '../../domain/format'
import { accounts, currentMonth, driverSteps, monthlyTrend } from './monthlyData'
import { ChoiceGroup, Metrics, amount, amountTone, delta } from './ui'

const width = 960
const height = 236
const x = (index: number, count: number) => 108 + index * (798 / (count - 1))
const y = (value: number) => 184 - (value - 6000000) / 19000
const ticks = [6000000, 7000000, 8000000, 9000000]
const basisOptions = [{ id: 'nominal', label: '명목 갭' }, { id: 'adjusted', label: '영업일수 보정' }] as const

function Plot({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="insights-scroll" role="region" aria-label={label} tabIndex={0}>
      <svg className="insights-plot" viewBox={`0 0 ${width} ${height}`} role="group" aria-label={label}>
        <g aria-hidden="true">{ticks.map((value) => (
          <g key={value}>
            <line x1="82" x2="950" y1={y(value)} y2={y(value)} className="insights-gridline" />
            <text x="76" y={y(value) + 4} textAnchor="end" className="num">{amount(value)}</text>
          </g>
        ))}</g>
        {children}
      </svg>
    </div>
  )
}

function Marker({ px, py, spread, label, axisLabel, selected, onSelect, children }: {
  px: number; py: number; spread: number; label: string; axisLabel: string; selected: boolean; onSelect: () => void; children: ReactNode
}) {
  return (
    <g role="button" tabIndex={0} aria-label={label} aria-pressed={selected} className="insights-marker"
      onClick={onSelect} onKeyDown={(event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return
        event.preventDefault()
        onSelect()
      }}>
      <rect className="insights-hit" x={px - spread / 2} y="16" width={spread} height="210" rx="4" />
      <g aria-hidden="true">
        {children}
        <circle className="insights-selection" cx={px} cy={py} r="8" />
        <text className="insights-axis-label" x={px} y="215" textAnchor="middle">{axisLabel}</text>
      </g>
    </g>
  )
}

function buildActualPath() {
  let begins = true
  return monthlyTrend.map(({ actual }, index) => {
    if (actual == null) {
      begins = true
      return ''
    }
    const point = `${begins ? 'M' : 'L'}${x(index, monthlyTrend.length)},${y(actual)}`
    begins = false
    return point
  }).join(' ')
}

function TrendDetail({ month, plan, actual }: (typeof monthlyTrend)[number]) {
  const gap = actual == null ? null : actual - plan
  return (
    <section className="insights-detail" aria-label="선택한 월 상세" aria-live="polite">
      <h3>{formatMonthLong(month)}</h3>
      <Metrics items={[
        { label: '계획', value: amount(plan) },
        { label: '실적', value: actual == null ? '미집계' : amount(actual) },
        { label: '차이', value: gap == null ? '—' : delta(gap), tone: gap == null ? '' : amountTone(gap) },
      ]} />
      {gap == null && <p>실적이 집계되면 계획 대비 차이를 계산할 수 있습니다.</p>}
    </section>
  )
}

export function TrendChart() {
  const [selected, setSelected] = useState(monthlyTrend.length - 1)
  const position = (index: number) => x(index, monthlyTrend.length)
  return (
    <>
      <div className="insights-chart-key"><span className="key-plan">계획</span><span className="key-actual">실적</span></div>
      <Plot label="최근 12개월 영업이익 계획과 실적">
        <polyline aria-hidden="true" className="insights-plan-line" points={monthlyTrend.map(({ plan }, index) => `${position(index)},${y(plan)}`).join(' ')} />
        <path aria-hidden="true" className="insights-actual-line" d={buildActualPath()} />
        {monthlyTrend.map(({ month, plan, actual }, index) => {
          const px = position(index)
          const py = y(actual ?? plan)
          const gap = actual == null ? null : actual - plan
          const label = `${formatMonthLong(month)} ${gap == null ? '실적 미집계' : `계획 대비 ${delta(gap)}`}`
          return (
            <Marker key={month} px={px} py={py} spread={68} label={label} axisLabel={month.slice(2).replace('-', '.')} selected={selected === index} onSelect={() => setSelected(index)}>
              {gap != null && <line className={`insights-gap-line ${amountTone(gap)}`} x1={px} x2={px} y1={y(plan)} y2={py} />}
              <circle className="insights-plan-point" cx={px} cy={y(plan)} r="3.5" />
              {gap == null ? <text x={px} y="135" textAnchor="middle">미집계</text> : <circle className="insights-actual-point" cx={px} cy={py} r="4.5" />}
              {gap != null && index >= 9 && <text x={px} y={py + 20} textAnchor="middle" className={`num ${amountTone(gap)}`}>{delta(gap)}</text>}
            </Marker>
          )
        })}
      </Plot>
      <TrendDetail {...monthlyTrend[selected]} />
    </>
  )
}

export function AccountChart() {
  const [selected, setSelected] = useState(0)
  const account = accounts[selected]
  const min = -1400000
  const range = 2000000
  const percent = (value: number) => (value - min) / range * 100
  return (
    <>
      <div className="insights-bars" role="group" aria-label="조직과 계정별 영업이익 기여">
        {accounts.map(({ id, org, account: name, gap }, index) => (
          <button type="button" className="insights-bar-row" key={id} aria-pressed={selected === index} onClick={() => setSelected(index)}>
            <span><strong>{org}</strong><small>{name}</small></span>
            <span className="insights-bar-track" aria-hidden="true">
              <span className={amountTone(gap)} style={{ insetInlineStart: `${percent(Math.min(0, gap))}%`, width: `${Math.abs(gap) / range * 100}%` }} />
            </span>
            <strong className={`num ${amountTone(gap)}`}>{delta(gap)}</strong>
          </button>
        ))}
      </div>
      <section className="insights-detail" aria-label="선택한 계정 상세" aria-live="polite">
        <h3>{account.org} · {account.account}</h3>
        <Metrics items={[
          { label: '계정 실적', value: amount(account.actual) },
          { label: '손익 차이', value: delta(account.gap), tone: amountTone(account.gap) },
          { label: '상대 차이', value: formatDeltaRate(account.rate) },
        ]} />
        <p>{account.reason}</p>
      </section>
    </>
  )
}

function DriverDetail({ step, baseline, adjusted }: {
  step: ReturnType<typeof driverSteps>['steps'][number]; baseline: number; adjusted: boolean
}) {
  const totalGap = currentMonth.actual - baseline
  const items = step.gap != null && step.before != null
    ? [{ label: '반영 전', value: amount(step.before) }, { label: '기여', value: delta(step.gap), tone: amountTone(step.gap) }, { label: '반영 후', value: amount(step.total) }]
    : step.label === '실적'
      ? [{ label: adjusted ? '보정 계획' : '계획', value: amount(baseline) }, { label: '실적', value: amount(currentMonth.actual) }, { label: '차이', value: delta(totalGap), tone: amountTone(totalGap) }]
      : [{ label: '영업이익 계획', value: amount(step.total) }]
  return (
    <section className="insights-detail" aria-label="선택한 요인 상세" aria-live="polite">
      <h3>{step.label}</h3>
      <Metrics items={items} />
      <p>{step.reason}</p>
    </section>
  )
}

export function DriverChart() {
  const [basis, setBasis] = useState<'nominal' | 'adjusted'>('nominal')
  const [selection, setSelection] = useState('실적')
  const adjusted = basis === 'adjusted'
  const { baseline, steps } = driverSteps(adjusted)
  const selected = steps.find((step) => step.label === selection) ?? steps[steps.length - 1]
  return (
    <>
      <ChoiceGroup label="영업일수 보정 기준" options={basisOptions} selected={basis} onChange={(value) => {
        setBasis(value)
        if (value === 'nominal' && selection === '영업일 −1일') setSelection('실적')
      }} />
      <Plot label="요인별 누적 영업이익">
        <polyline aria-hidden="true" className="insights-actual-line" points={steps.map(({ total }, index) => `${x(index, steps.length)},${y(total)}`).join(' ')} />
        {steps.map((step, index) => {
          const { total, gap, label } = step
          const px = x(index, steps.length)
          const py = y(total)
          const tone = gap == null ? '' : amountTone(gap)
          const value = gap == null ? amount(total) : delta(gap)
          return (
            <Marker key={label} px={px} py={py} spread={100} label={`${label} ${value}`} axisLabel={label} selected={selected.label === label} onSelect={() => setSelection(label)}>
              <circle cx={px} cy={py} r="5" className={`insights-actual-point ${tone}`} />
              <text x={px} y={py - 14} textAnchor="middle" className={`num ${tone}`}>{value}</text>
            </Marker>
          )
        })}
      </Plot>
      <DriverDetail step={selected} baseline={baseline} adjusted={adjusted} />
    </>
  )
}
