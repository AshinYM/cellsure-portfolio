import { Icon, type IconName } from './Icon'
import type { ReactNode } from 'react'
import { deltaSentiment, formatAmount, formatDelta, spokenAmount, type DeltaPolarity } from '../domain/format'
import { approvedMonthlyAmount, type MonthlyAmount, type Waterfall } from '../domain/homeOverview'

/** 화면 맨 위 요약 지표 띠. 지표는 그 화면에서 판단에 쓰는 것만 두고, 숫자마다 무엇의 몇인지 설명을 붙인다. */
export function Stats({ children }: { children: ReactNode }) {
  return <div className="stats">{children}</div>
}

type StatProps = {
  label: string
  value: ReactNode
  unit?: string
  /** 숫자가 뜻하는 바를 한 줄로 */
  note?: ReactNode
  /** brand: 내가 할 일이 있음 · gap: 살펴봐야 함 */
  tone?: 'brand' | 'gap'
  /** 오른쪽 아래의 선 아이콘(장식, 낭독기에 읽히지 않음) */
  icon?: IconName
  /** 숫자를 거드는 작은 그림(막대 등) */
  children?: ReactNode
}

export function Stat({ label, value, unit, note, tone, icon, children }: StatProps) {
  return (
    <div className="stat" role="group" aria-label={label} data-tone={tone}>
      <p className="stat-label">{label}</p>
      <p className="stat-value">{value}{unit && <span>{unit}</span>}</p>
      {children}
      {note && <p className="stat-note">{note}</p>}
      {icon && <span className="stat-icon"><Icon name={icon} size={36} /></span>}
    </div>
  )
}

export type Segment = { label: string; value: number; tone: 'approved' | 'pending' | 'rejected' | 'muted' | 'share' }

/** 구성 비율 막대. 색만으로 읽지 않도록 아래에 이름과 숫자를 적고, 낭독기에는 한 문장으로 읽힌다. */
export function StackBar({ label, segments, hideLegend }: { label: string; segments: Segment[]; hideLegend?: boolean }) {
  const shown = segments.filter((s) => s.value > 0)
  const total = shown.reduce((sum, s) => sum + s.value, 0)
  // 같은 색의 몫은 진하기로 나눈다(막대와 범례가 같은 진하기를 쓴다).
  const shade = (s: Segment, index: number) => (s.tone === 'share' ? Math.max(0.3, 1 - index * 0.22) : undefined)
  return (
    <div className="stack">
      <div className="stack-bar" role="img" aria-label={`${label}: ${shown.map((s) => `${s.label} ${s.value}`).join(', ')}`}>
        {shown.map((s, index) => <i key={s.label} data-tone={s.tone} style={{ width: `${(s.value / total) * 100}%`, opacity: shade(s, index) }} />)}
      </div>
      {!hideLegend && <ul className="stack-legend" aria-hidden="true">{shown.map((s, index) => <li key={s.label}><i data-tone={s.tone} style={{ opacity: shade(s, index) }} />{s.label} <b>{s.value}</b></li>)}</ul>}
    </div>
  )
}

/** 진행 막대(0~1). 옆에 숫자가 있으므로 그림은 낭독기에서 숨긴다. */
export function Progress({ ratio, tone }: { ratio: number; tone?: 'gap' }) {
  return <span className="progress" data-tone={tone} aria-hidden="true"><i style={{ width: `${Math.min(1, Math.max(0, ratio)) * 100}%` }} /></span>
}

/** 증감 막대: 가운데를 0으로 두고 방향과 계정 성격(수익↑ 좋음, 비용↑ 나쁨)으로 색을 구분한다. */
export function DeltaBar({ value, max, polarity = 'neutral' }: { value: number; max: number; polarity?: DeltaPolarity }) {
  const width = max > 0 ? (Math.abs(value) / max) * 50 : 0
  const sentiment = deltaSentiment(String(value), polarity)
  return <span className="delta-bar" aria-hidden="true"><i data-dir={value < 0 ? 'down' : 'up'} data-sentiment={sentiment} style={{ width: `${width}%` }} /></span>
}

const PLOT_HEIGHT = 144
const PLOT_INSET = 8
const BRIDGE_SLOT = 104
const BRIDGE_BAR = 44
const MONTH_SLOT = 80
const MONTH_BAR = 16

// 금액 표에는 십진 문자열을 쓰고 픽셀 좌표에만 부동소수점을 사용한다.
function chartScale(amounts: number[]) {
  const min = Math.min(0, ...amounts)
  const max = Math.max(0, ...amounts)
  return (value: number) => PLOT_INSET + (max - value) / (max - min || 1) * (PLOT_HEIGHT - 2 * PLOT_INSET)
}

function ChartBar({ x, from, to, width, tone, title }: { x: number; from: number; to: number; width: number; tone: string; title?: string }) {
  return <rect className="chart-bar" data-tone={tone} x={x} y={Math.min(from, to)} width={width} height={Math.max(2, Math.abs(to - from))}>{title && <title>{title}</title>}</rect>
}

/** 증감이 합계에 비해 작으면 0부터 그린 막대에서 보이지 않는다. 브리지 축 아래를 얼마나 남길지(증감 폭 대비, 합계 대비) */
const BRIDGE_PAD_OF_SPAN = 0.6
const BRIDGE_PAD_OF_TOTAL = 0.02

/** 2자리 유효숫자로 내림한 축 시작값(읽기 쉬운 숫자) */
function niceFloor(value: number): number {
  if (value <= 0) return value
  const unit = 10 ** Math.max(0, Math.floor(Math.log10(value)) - 1)
  return Math.floor(value / unit) * unit
}

/**
 * 재무 브리지처럼 축을 합계 근처부터 시작한다. 합계 막대는 아래가 잘려 보이고(축 생략을 글로 알린다),
 * 증감 막대는 눈에 보이는 크기가 된다. 값이 0을 걸치면 0부터 그린다.
 */
function bridgeScale(steps: Waterfall['steps']) {
  const points = steps.flatMap(({ from, to, organizationId }) => (organizationId ? [from, to] : [to])).map(Number)
  const lo = Math.min(...points)
  const hi = Math.max(...points)
  const pad = Math.max((hi - lo) * BRIDGE_PAD_OF_SPAN, Math.abs(hi) * BRIDGE_PAD_OF_TOTAL)
  const floor = lo > 0 ? Math.max(0, niceFloor(lo - pad)) : Math.min(0, lo - pad)
  const ceiling = hi + pad / 2
  const y = (value: string) => Math.min(PLOT_HEIGHT, PLOT_INSET + (ceiling - Number(value)) / (ceiling - floor || 1) * (PLOT_HEIGHT - 2 * PLOT_INSET))
  return { y, floor: floor > 0 ? String(floor) : null }
}

export function WaterfallChart({ steps, label, labels, compact }: { steps: Waterfall['steps']; label: string; labels: string[]; compact?: boolean }) {
  const { y, floor } = bridgeScale(steps)
  const width = steps.length * BRIDGE_SLOT
  const left = (index: number) => index * BRIDGE_SLOT + (BRIDGE_SLOT - BRIDGE_BAR) / 2
  const amountLabel = (index: number) => steps[index].organizationId ? formatDelta(steps[index].amount) : formatAmount(steps[index].amount)
  return <div className="home-chart-scroll" tabIndex={0} role="region" aria-label="조직별 증감 차트">
    <div style={compact ? undefined : { minInlineSize: width }}>
      <svg className="home-chart" role="img" aria-label={label} viewBox={`0 0 ${width} ${PLOT_HEIGHT}`} preserveAspectRatio="none">
        {floor == null && <line className="chart-axis" x1={0} x2={width} y1={y('0')} y2={y('0')} />}
        {steps.map(({ organizationId, amount, from, to }, index) => {
          const tone = !organizationId || amount === '0' ? 'neutral' : amount.startsWith('-') ? 'down' : 'up'
          return <g key={organizationId ?? index}>
            {index > 0 && <line className="chart-connector" x1={left(index - 1) + BRIDGE_BAR} x2={left(index)} y1={y(steps[index - 1].to)} y2={y(steps[index - 1].to)} />}
            <ChartBar x={left(index)} from={y(from)} to={y(to)} width={BRIDGE_BAR} tone={tone} title={compact ? `${labels[index]} · ${amountLabel(index)}천원` : undefined} />
          </g>
        })}
      </svg>
      {floor != null && <p className="hint muted chart-note">세로축은 {formatAmount(floor)}천원부터 시작합니다(증감이 보이도록 아래를 생략).</p>}
      {compact ? <ul className="bridge-labels" aria-label="증감 금액">
        {labels.map((name, index) => <li key={index}>
          <span tabIndex={0} aria-label={`${name} ${spokenAmount(amountLabel(index))}천원`}>{name}<small aria-hidden="true">{amountLabel(index)}</small></span>
        </li>)}
      </ul> : <table className="home-chart-values" aria-label="워터폴 금액 (천원)">
        <thead><tr>{steps.map(({ organizationId }, index) => <th key={organizationId ?? index} scope="col">{labels[index]}</th>)}</tr></thead>
        <tbody><tr>{steps.map(({ organizationId, amount }, index) => {
          const text = organizationId ? formatDelta(amount) : formatAmount(amount)
          return <td key={organizationId ?? index} aria-label={spokenAmount(text)}>{text}</td>
        })}</tr></tbody>
      </table>}
    </div>
  </div>
}

const MONTH_SERIES = [{ key: 'plan', label: '계획', tone: 'plan' }, { key: 'actual', label: '실적', tone: 'actual' }, { key: 'estimate', label: '승인 추정', tone: 'estimate' }] as const

function monthlyBars(row: MonthlyAmount) {
  const parts = MONTH_SERIES.flatMap(({ key, tone }) => row[key] == null ? [] : [{ key, tone, amount: Number(row[key]) }])
  const actual = Number(row.actual ?? 0)
  return parts.map((part) => {
    const from = part.key === 'estimate' && Math.sign(part.amount) === Math.sign(actual) ? actual : 0
    return { ...part, from, to: from + part.amount }
  })
}

export function MonthlyAmountChart({ months, current, label }: { months: MonthlyAmount[]; current: string; label: string }) {
  const bars = months.map(monthlyBars)
  const y = chartScale(bars.flatMap((series) => series.map(({ to }) => to)))
  const width = (months.length + 1) * MONTH_SLOT
  return <div className="home-chart-scroll" tabIndex={0} role="region" aria-label="월별 금액 차트">
    <div style={{ minInlineSize: width }}>
      <svg className="home-chart" role="img" aria-label={label} viewBox={`0 0 ${width} ${PLOT_HEIGHT}`} preserveAspectRatio="none">
        <line className="chart-axis" x1={MONTH_SLOT} x2={width} y1={y(0)} y2={y(0)} />
        {months.map((row, index) => {
          const x = (index + 1) * MONTH_SLOT
          const isCurrent = row.month === current
          return <g key={row.month} data-current={isCurrent || undefined}>
            {isCurrent && <rect className="chart-current" x={x} width={MONTH_SLOT} height={PLOT_HEIGHT} />}
            {bars[index].map(({ key, tone, from, to }) => <ChartBar key={key}
              x={x + (key === 'plan' ? 18 : 44)} from={y(from)} to={y(to)} width={MONTH_BAR} tone={tone} />)}
          </g>
        })}
      </svg>
      <table className="home-chart-values" aria-label="월별 계획·실적·승인 추정 금액 (천원)">
        <thead><tr><th scope="col">천원</th>{months.map(({ month }) => <th key={month} scope="col"
          aria-current={month === current || undefined}>{Number(month.slice(5, 7))}월</th>)}</tr></thead>
        <tbody>{MONTH_SERIES.map(({ key, label: series, tone }) => <tr key={key}>
          <th scope="row"><i className="chart-key" data-tone={tone} aria-hidden="true" />{series}</th>
          {months.map((row) => <td key={row.month} data-current={row.month === current || undefined}
            aria-label={spokenAmount(formatAmount(row[key]))}>{formatAmount(row[key])}</td>)}
        </tr>)}
        <tr><th scope="row">실적 + 추정</th>{months.map(({ month, actual, estimate }) => {
          const total = formatAmount(approvedMonthlyAmount(actual, estimate))
          return <td key={month} data-current={month === current || undefined} aria-label={spokenAmount(total)}>{total}</td>
        })}</tr></tbody>
      </table>
    </div>
  </div>
}
