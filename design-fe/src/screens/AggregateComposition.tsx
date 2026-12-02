import type { AggregateView } from '../api/endpoints'
import { useSession } from '../app/session'
import { formatAmount, formatMonth, spokenAmount } from '../domain/format'
import { monthsWithAmounts } from './aggregateShared'
import { compositionChart, type CompositionColumn } from './compositionChart'

const PLOT_HEIGHT = 176
const PLOT_TOP = 8
/** 한 달 칸의 너비와 그 안의 막대 너비(화면 단위). 칸이 넓어지면 막대도 같은 비율로 늘어난다. */
const SLOT = 64
const BAR = 28
/** 쌓인 조직 사이를 띄우는 바탕색 틈 */
const SEGMENT_GAP = 2

function scale(min: number, max: number) {
  const span = max - min || 1
  return (value: number) => PLOT_TOP + ((max - value) / span) * (PLOT_HEIGHT - PLOT_TOP)
}

function Column({ column, index, y, slotOf, labelOf }: {
  column: CompositionColumn; index: number; y: (value: number) => number
  slotOf: (ledgerId: string) => string; labelOf: (ledgerId: string) => string
}) {
  const x = index * SLOT + (SLOT - BAR) / 2
  const month = formatMonth(column.month)
  const spoken = column.parts.map(({ ledgerId, raw }) => `${labelOf(ledgerId)} ${formatAmount(raw)}`).join(', ')
  return <g role="img" aria-label={`${month} 조직별 구성: ${spoken}`}>
    {column.parts.map(({ ledgerId, raw, from, to, share }) => {
      const top = Math.min(y(from), y(to))
      const height = Math.max(0, Math.abs(y(to) - y(from)) - SEGMENT_GAP)
      const ratio = share > 0 ? ` (${Math.round(share * 100)}%)` : ''
      return <rect key={ledgerId} className="composition-bar" data-slot={slotOf(ledgerId)}
        x={x} y={to < from ? top + SEGMENT_GAP : top} width={BAR} height={height}>
        <title>{`${month} ${labelOf(ledgerId)} ${formatAmount(raw)}천원${ratio}`}</title>
      </rect>
    })}
  </g>
}

/** 월별 조직 구성: 달마다 조직 승인분을 한 막대에 쌓는다. 조직마다 색이 다르고, 정확한 금액은 위 표와 막대 툴팁에 있다. */
export function AggregateComposition({ aggregate, account }: { aggregate: AggregateView; account: string }) {
  const { orgName } = useSession()
  const chart = compositionChart(aggregate, account, monthsWithAmounts(aggregate.values, account), orgName)
  if (!chart.series.length) return <p className="hint muted">고른 계정에 조직 승인분이 없습니다.</p>
  const y = scale(chart.min, chart.max)
  const width = chart.columns.length * SLOT
  const bySeries = new Map(chart.series.map((s) => [s.ledgerId, s]))
  const slotOf = (id: string) => bySeries.get(id)?.slot ?? 'other'
  const labelOf = (id: string) => bySeries.get(id)?.label ?? '—'
  return <div className="composition-chart">
    <ul className="composition-legend" aria-label="조직 색">
      {chart.series.map(({ ledgerId, label, slot }) => <li key={ledgerId}><i data-slot={slot} aria-hidden="true" />{label}</li>)}
    </ul>
    <div className="composition-scroll" tabIndex={0} role="region" aria-label="월별 조직 구성 차트">
      <div style={{ minInlineSize: width }}>
        <svg className="composition-plot" role="group" aria-label={`${account} 월별 조직 구성(천원)`}
          viewBox={`0 0 ${width} ${PLOT_HEIGHT}`} preserveAspectRatio="none">
          <line className="chart-axis" x1={0} x2={width} y1={y(0)} y2={y(0)} />
          {chart.columns.map((column, index) => <Column key={column.month} column={column} index={index} y={y} slotOf={slotOf} labelOf={labelOf} />)}
        </svg>
        <table className="home-chart-values" aria-label="월별 조직 승인분 합계 (천원)">
          <thead><tr>{chart.columns.map(({ month }) => <th key={month} scope="col">{Number(formatMonth(month).slice(5, 7))}월</th>)}</tr></thead>
          <tbody><tr>{chart.columns.map(({ month, total }) => {
            const text = formatAmount(total)
            return <td key={month} aria-label={spokenAmount(text)}>{text}</td>
          })}</tr></tbody>
        </table>
      </div>
    </div>
    <p className="hint muted chart-note">막대 아래 숫자는 그 달 조직 승인분 합계(천원, Contingency 제외)입니다. 조직별 금액은 막대에 마우스를 올리거나 위 표에서 봅니다.</p>
  </div>
}
