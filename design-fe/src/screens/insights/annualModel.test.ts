import { describe, expect, test } from 'vitest'
import type { AnnualInsightAccount, AnnualInsightsData } from '../../api/annualInsights'
import { baselineLabel, demoCases, fromInsights, methodText, outsideMonths, rankForReview, submissionLabel, totals } from './annualModel'

const months = (year: number) => Array.from({ length: 12 }, (_, index) => `${year}-${String(index + 1).padStart(2, '0')}`)

const account = (overrides: Partial<AnnualInsightAccount> = {}): AnnualInsightAccount => ({
  org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '수선유지비',
  // 2025년 12월 + 2026년 1~12월: 화면은 마지막 12개월만 쓴다
  history: ['2025-12', ...months(2026)].map((month, index) => ({ month, plan: '170000', actual: index === 0 ? '100000' : '250000' })),
  submitted: months(2027).map(month => ({ month, amount: '170000' })),
  submitted_versions: [{ id: 'v1', status: 'PENDING_REVIEW' }],
  baseline: {
    model_type: 'FALLBACK_6M_MEDIAN_MAD', is_synthetic_data: false, synthetic_notice: '',
    months: months(2027).map(year_month => ({ year_month, baseline: '263000', lo80: '229000', hi80: '297000' })),
  },
  baseline_status: 'READY',
  ...overrides,
})

const insights = (accounts: AnnualInsightAccount[], withAdvice = true): AnnualInsightsData => ({
  start_month: '2025-12', end_month: '2026-12', plan_year: 2027, accounts,
  analysis: {
    recurring_causes: withAdvice ? [{ group_key: 'g1', org_id: 'org-a', account_code: '5100', repeat_month_count: 3, cause_summaries: ['노후 설비 반복 보수'] }] : [],
    advice_items: withAdvice ? [{ group_key: 'g1', advice_text: '경상 유지보수로 보고 기준선을 다시 잡습니다.', citation_ids: ['REF-01'] }] : [],
    citations: [{ ref_id: 'REF-01', doc_id: 'd1', year_month: '2026-03', evidence_quote: '감속기 노후 부품을 교체했습니다.' }],
    next_year_calendar: { summary_note: '' },
  },
})

describe('차년도 계획 제안', () => {
  test('합성 예시는 시안 숫자 그대로 합계와 차이를 낸다', () => {
    const [repair, marketing] = demoCases
    expect(totals(repair)).toEqual({ plan: 2058000, baseline: 3156000, diff: -1098000, rate: expect.closeTo(-34.79, 2) })
    expect(outsideMonths(repair)).toHaveLength(12)
    expect(outsideMonths(marketing)?.map(({ month }) => month)).toContain(12)
  })

  test('원장 응답의 최근 12개월 실적과 차년도 제출·기준선을 천원으로 유지한다', () => {
    const [item] = fromInsights(insights([account()]))
    expect(item.actual).toHaveLength(12)
    expect(item.actual[0]).toBe(250000)
    expect(item.actualMonths).toEqual(months(2026))
    expect(item.planYear).toBe(2027)
    expect(item.submitted[0]).toBe(170000)
    expect([item.baseline?.[0], item.low?.[0], item.high?.[0]]).toEqual([263000, 229000, 297000])
    expect(totals(item)).toEqual({ plan: 2040000, baseline: 3156000, diff: -1116000, rate: expect.closeTo(-35.36, 2) })
  })

  test('과거 패턴, 제출 상태와 반복 소명 근거를 계정에 맞춰 표시한다', () => {
    const [item, other] = fromInsights(insights([account(), account({ org_id: 'org-b' })]))
    expect(item.historicalPattern).toBe('비교 가능한 12개월 중 12개월에서 확정 실적이 기존 계획을 웃돌았습니다.')
    expect(submissionLabel(item)).toBe('검토 중')
    expect(item.causes).toEqual([{
      id: 'g1', summary: '노후 설비 반복 보수', repeatMonths: 3,
      advice: ['경상 유지보수로 보고 기준선을 다시 잡습니다.'],
      cites: [{ ref: 'REF-01', month: '2026-03', quote: '감속기 노후 부품을 교체했습니다.' }],
    }])
    expect(other.causes).toEqual([])
  })

  test('12월 실적이나 월별 계획이 빠졌으면 비교 불가 사유를 보존한다', () => {
    const [item, partial] = fromInsights(insights([
      account({ baseline: null, baseline_status: 'HISTORY_UNALIGNED', submitted_versions: [] }),
      account({ baseline: null, baseline_status: 'PLAN_INCOMPLETE', submitted: [], submitted_versions: [] }),
    ], false))
    expect(outsideMonths(item)).toBeNull()
    expect(totals(item).baseline).toBeNull()
    expect(baselineLabel(item)).toBe('12월 확정 실적 필요')
    expect(methodText(item)).toBe('차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.')
    expect(partial.submitted).toEqual(Array(12).fill(null))
    expect(baselineLabel(partial)).toBe('계획 제출 미완료')
    expect(submissionLabel(partial)).toBe('미제출')
  })

  test('기준선 모델에 따라 산출 방식 문구를 고른다', () => {
    expect(methodText(demoCases[0])).toContain('최근 6개월 실적의 중앙값으로 평활화')
    expect(methodText(demoCases[2])).toContain('추세를 연장한 선형 기준선')
    const [seasonal] = fromInsights(insights([account({ baseline: { ...account().baseline!, model_type: 'OLS_TREND_FOURIER' } })]))
    expect(methodText(seasonal)).toContain('추세와 계절 패턴을 함께 반영')
  })

  test('월별 참고 범위 경계는 포함하고 경계까지의 거리로 이탈 월을 정렬한다', () => {
    const submitted = months(2027).map((month, index) => ({ month, amount: ['229000', '297000', '200000', '330000'][index] ?? '263000' }))
    const [item] = fromInsights(insights([account({ submitted })]))
    expect(outsideMonths(item)?.map(({ month, direction, distance }) => [month, direction, distance])).toEqual([
      [4, '상회', 33000], [3, '하회', 29000],
    ])
  })

  test('연간 차이가 상쇄돼도 이탈 월수가 많으면 먼저 배치하고 미산출은 뒤에 둔다', () => {
    const incomplete = account({ org_id: 'incomplete', baseline: null, baseline_status: 'PLAN_INCOMPLETE' })
    const inside = account({ org_id: 'inside', submitted: months(2027).map(month => ({ month, amount: '297000' })) })
    const canceling = account({ org_id: 'canceling', submitted: months(2027).map((month, index) => ({ month, amount: index % 2 ? '300000' : '226000' })) })
    const rows = rankForReview(fromInsights(insights([incomplete, inside, canceling])))
    expect(rows.map(({ item }) => item.orgId)).toEqual(['canceling', 'inside', 'incomplete'])
    expect(rows.map(({ amounts }) => amounts.diff)).toEqual([0, 408000, null])
  })
})
