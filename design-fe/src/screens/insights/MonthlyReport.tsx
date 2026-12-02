import { useState } from 'react'
import { formatDeltaRate, joinKept } from '../../domain/format'
import { Causes } from './Causes'
import { AccountChart, DriverChart, TrendChart } from './MonthlyCharts'
import { currentMonth, monthlyTrend } from './monthlyData'
import { ChoiceGroup, Metrics, Panel, amount, delta } from './ui'

const charts = [
  { id: 'trend', label: '12개월 추세', title: '최근 12개월 영업이익 계획·실적 갭 추세', Content: TrendChart },
  { id: 'account', label: '조직·계정별 손익 차이', title: '조직·계정별 손익 차이', Content: AccountChart },
  { id: 'driver', label: '영업이익 변동 요인', title: '영업이익 변동 요인', Content: DriverChart },
] as const

export function MonthlyReport() {
  const [chart, setChart] = useState<(typeof charts)[number]['id']>('trend')
  const { plan, actual } = currentMonth
  const gap = actual - plan
  const lastQuarterGap = monthlyTrend.slice(-3).reduce((total, month) => total + (month.actual ?? month.plan) - month.plan, 0)
  const { title, Content } = charts.find(({ id }) => id === chart) ?? charts[0]
  const subtitle = chart === 'trend' ? joinKept(['최근 3개월 연속 계획 하회', `누적 차이 ${delta(lastQuarterGap)}`]) :
    chart === 'account' ? '막대를 고르면 계정 실적과 변동 요인을 볼 수 있습니다.' :
      '선은 누적 영업이익, 점 위 숫자는 각 요인의 기여액입니다.'
  return (
    <>
      <Panel title="전사 월간 리포트" subtitle={joinKept(['전사 연결', '2026년 10월', '계획 대비 확정 실적'])} unit>
        <div className="insights-card-body">
          <Metrics items={[
            { label: '계획', value: amount(plan) },
            { label: '실적', value: amount(actual) },
            { label: '차이', value: `${delta(gap)} (${formatDeltaRate(String(gap / plan))})`, tone: 'insights-loss' },
          ]} />
          <p className="insights-note">원재료비 증가와 외주가공비 초과가 영업이익을 낮춘 주요 요인입니다.</p>
        </div>
      </Panel>

      <Panel title={title} subtitle={subtitle} unit>
        <div className="insights-card-body">
          <ChoiceGroup label="손익 분석 그래프" options={charts} selected={chart} onChange={setChart} />
          <Content />
        </div>
      </Panel>
      <Causes />
    </>
  )
}
