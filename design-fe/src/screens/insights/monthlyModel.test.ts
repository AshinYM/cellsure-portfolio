import { describe, expect, test } from 'vitest'
import { CURRENT, rows } from './monthlyData'
import {
  ALL, causeTotals, kindsIn, missCount, plainText, priorQuarter, profitDrivers, reportMetrics, sampleReportSeries, scopes, series, signed, stats, summaryLines,
} from './monthlyModel'

describe('전사 월간 리포트 계산', () => {
  test('전사 10월 영업이익은 계획 8,400 대비 실적 6,980으로 83.1%를 달성한다', () => {
    const op = stats(series('전사', 'op'), CURRENT)
    expect([op.plan, op.actual]).toEqual([8400, 6980])
    expect(op.rate.toFixed(1)).toBe('83.1')
  })

  test('매출·영업비용 당월과 누계, 전년 동기 대비를 계산한다', () => {
    const rev = stats(series('전사', 'rev'), CURRENT)
    const cost = stats(series('전사', 'cost'), CURRENT)
    expect([rev.plan, rev.actual, cost.plan, cost.actual]).toEqual([47770, 48250, 39370, 41270])
    expect(cost.rate.toFixed(1)).toBe('104.8')
    expect(rev.yoy.toFixed(1)).toBe('7.5')
    expect(stats(series('전사', 'op'), CURRENT).yoy.toFixed(1)).toBe('-13.7')
  })

  test('1~10월 중 5개월이 계획에 못 미쳤고 누계 달성률은 100.2%다', () => {
    const op = series('전사', 'op')
    const total = stats(op, CURRENT)
    expect(missCount(op, 'op')).toBe(5)
    expect(total.ytdRate.toFixed(1)).toBe('100.2')
    expect(total.ytdActual - total.ytdPlan).toBe(151)
  })

  test('10월은 분기 첫 달이라 3분기 실적과 2분기 대비 증감을 낸다', () => {
    const quarter = priorQuarter(ALL, CURRENT, reportMetrics.map(metric => ({ metric, series: sampleReportSeries(ALL, metric) })))
    expect(quarter?.rows.map(({ actual }) => actual)).toEqual(['143878000', '119344000', '24534000'])
    expect(quarter?.rows.map(({ change }) => change?.toFixed(1))).toEqual(['0.4', '1.3', '-3.5'])
  })

  test('비용만 있는 조직은 영업비용만 다루고 직전 분기 대비는 내지 않는다', () => {
    expect(scopes).toEqual(['전사', 'A', 'B', 'C', 'D', 'E'])
    expect(kindsIn('C')).toEqual(['cost'])
    expect(priorQuarter('C', CURRENT, [{ metric: 'cost', series: sampleReportSeries('C', 'cost') }])).toBeNull()
  })

  test('요약 설명은 매출 1줄·영업비용 1줄로 가장 큰 차이 계정과 원인을 쓴다', () => {
    const lines = summaryLines('전사')
    expect(lines.map(({ label }) => label)).toEqual(['매출', '영업비용'])
    expect(lines[1].text[1]).toEqual({ text: '+1,240,000(+9.5%)', tone: 'loss' })
    expect(plainText(lines[0].text)).toBe('조직A 제품매출이 계획보다 +480,000(+1.0%) 많았습니다. 유럽 OEM 물량 조기 수주 영향입니다.')
    expect(plainText(lines[1].text)).toBe('원재료비가 계획보다 +1,240,000(+9.5%) 더 들었습니다. 니켈·리튬 국제시세 상승 영향입니다. 판매관리비는 230,000 덜 썼지만 시점 차이입니다.')
  })

  test('영업이익 영향이 큰 계정부터 정렬하고 기여액 합계가 계획 대비 차이와 같다', () => {
    const { plan, actual, drivers } = profitDrivers()
    expect(drivers.map(([label, value]) => `${label} ${signed(value)}`)).toEqual([
      '원재료비 △1,240,000', '외주가공비 △510,000', '제품매출 +480,000', '기타 영업비용 △380,000', '판매관리비 +230,000',
    ])
    expect(plan + drivers.reduce((sum, [, impact]) => sum + impact, 0)).toBe(actual)
    expect(plan).toBe(8400)
  })

  test('원인 합계 = 조직 합계 = 계정 합계 = 영업이익 차이', () => {
    const { byCause, byOrg, byAccount } = causeTotals()
    const total = (values: Record<string, number>) => Object.values(values).reduce((sum, value) => sum + value, 0)
    expect([total(byCause), total(byOrg), total(byAccount)]).toEqual([-1420, -1420, -1420])
    expect(byOrg.C).toBe(-850)
    expect(rows.reduce((sum, row) => sum + row.impact, 0)).toBe(-1420)
  })
})
