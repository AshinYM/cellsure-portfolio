import { useState } from 'react'
import type { MonthlyCausesData } from '../../api/monthlyCauses'
import { cellGaps, coverageText, fromThousand, MATERIAL_AMOUNT, MATERIAL_RATE, monthTitle, OTHER_STEP, profitBridge } from './monthlyCauseSource'
import { num, signed, signedPercent, tone } from './monthlyModel'
import { Panel } from './ui'

const WIDTH = 640, HEIGHT = 280, SIDE = 8, TOP = 64, BOTTOM = 30

/** 계획 → 계정별 증감 → 실적 워터폴. 막대마다 금액을 적는다. active가 있으면 그 요인 막대만 진하게 둔다. */
function BridgePlot({ data, active }: { data: MonthlyCausesData; active: string | null }) {
  const { plan, actual, steps } = profitBridge(data)
  const levels = steps.reduce((list, step) => [...list, list[list.length - 1] + step.impact], [plan])
  const low = Math.min(0, ...levels), high = Math.max(0, ...levels)
  const y = (value: number) => TOP + (high - value) / (high - low || 1) * (HEIGHT - TOP - BOTTOM)
  const column = (WIDTH - SIDE * 2) / (steps.length + 2)
  const bar = column * 0.56
  const left = (index: number) => SIDE + column * index + (column - bar) / 2
  const center = (index: number) => SIDE + column * (index + 0.5)
  const bars = [
    { id: null, label: '계획', from: 0, to: plan, kind: 'plan', text: num(fromThousand(plan)) },
    ...steps.map((step, index) => ({ id: step.id, label: step.label, from: levels[index], to: levels[index + 1], kind: step.impact < 0 ? 'neg' : 'pos', text: signed(fromThousand(step.impact)) })),
    { id: null, label: '실적', from: 0, to: actual, kind: 'actual', text: num(fromThousand(actual)) },
  ]
  const total = actual - plan
  const last = bars.length - 1
  return (
    <div className="insights-scroll">
      <svg className={`monthly-plot monthly-bridge-plot${active ? ' has-active' : ''}`} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="group" aria-label="계획에서 실적까지 영업이익 변동">
        <path className={`monthly-bridge-total ${tone(total < 0)}`} d={`M${center(0)} 30V22H${center(last)}V30`} />
        <text x={(center(0) + center(last)) / 2} y={14} textAnchor="middle" className={total < 0 ? 'label-loss' : 'label-gain'}>
          총 순차이 {signed(fromThousand(total))}{plan ? ` (${signedPercent(total * 100 / Math.abs(plan))})` : ''}
        </text>
        <line className="monthly-grid" x1={SIDE} x2={WIDTH - SIDE} y1={y(0)} y2={y(0)} />
        {bars.map((item, index) => {
          const top = Math.min(y(item.from), y(item.to))
          return (
            <g key={`${item.label}-${index}`}>
              {index < last && <line className="monthly-bridge-link" x1={left(index) + bar} x2={left(index + 1)} y1={y(item.to)} y2={y(item.to)} />}
              <g className={item.id === null ? undefined : `monthly-bridge-step${item.id === active ? ' on' : ''}`}>
              <rect className={`monthly-bridge-bar ${item.kind}`} x={left(index)} y={top} width={bar} height={Math.max(1, Math.abs(y(item.from) - y(item.to)))} />
              <text x={center(index)} y={top - 6} textAnchor="middle" className={item.kind === 'neg' ? 'label-loss' : item.kind === 'pos' ? 'label-gain' : 'label-total'}>{item.text}</text>
              <text x={center(index)} y={HEIGHT - 10} textAnchor="middle">{item.label}</text>
              </g>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

function GapTable({ data, onActive }: { data: MonthlyCausesData; onActive: (step: string | null) => void }) {
  const { rows, other } = cellGaps(data)
  // 마우스나 키보드 초점이 머문 줄의 워터폴 막대를 강조한다.
  const link = (step: string) => ({ tabIndex: 0, onMouseEnter: () => onActive(step), onMouseLeave: () => onActive(null), onFocus: () => onActive(step), onBlur: () => onActive(null) })
  return (
    <div className="insights-scroll">
      <table className="monthly-org-table monthly-gap-table" aria-label="조직·계정별 손익 차이">
        <thead><tr><th scope="col">조직 · 계정</th><th scope="col">실적</th><th scope="col">절대 갭(Δ)</th><th scope="col">상대 갭(Δ%)</th></tr></thead>
        <tbody>
          {rows.map(row => (
            <tr key={`${row.org}|${row.account}`} {...link(row.step)}>
              <th scope="row"><b>{row.org}</b> · {row.account}</th>
              <td>{row.actual === null ? '—' : num(fromThousand(row.actual))}</td>
              <td className={tone(row.impact < 0)}>{signed(fromThousand(row.impact))}</td>
              <td>{row.rate === null ? '—' : signedPercent(row.rate)}</td>
            </tr>
          ))}
          {other && (
            <tr className="monthly-muted" {...link(OTHER_STEP)}>
              <th scope="row">기타 {other.count}개 조직·계정 (중요성 미만 합계)</th>
              <td>—</td><td className={tone(other.impact < 0)}>{signed(fromThousand(other.impact))}</td><td>—</td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

/** 원장 데이터 월간 리포트의 영업이익 변동 요인(워터폴)과 조직·계정별 손익 차이(표). 금액은 천원이다. */
export function MonthlyBridge({ data }: { data: MonthlyCausesData }) {
  const [active, setActive] = useState<string | null>(null)
  return (
    <div className="monthly-overview monthly-bridge-pair">
      <Panel title="영업이익 변동 요인" unit subtitle={<>
        {monthTitle(data.year_month)} 계획 대비 · 월간 원인 분석 기준<br />미승인 최신 제출본 갭 포함 가능 · {coverageText(data)}
      </>}>
        <div className="insights-card-body">
          <BridgePlot data={data} active={active} />
          <nav className="monthly-impact-links" aria-label="영업이익 영향 상세">
            <a href="#monthly-cause-map">원인 경로 보기</a>
          </nav>
        </div>
      </Panel>
      <Panel title="조직·계정별 손익 차이" unit
        subtitle={`중요성 기준(영향 ${num(fromThousand(MATERIAL_AMOUNT))} 또는 ±${MATERIAL_RATE}% 이상) 항목 강조 · 워터폴 연동`}>
        <div className="insights-card-body"><GapTable data={data} onActive={setActive} /></div>
      </Panel>
    </div>
  )
}
