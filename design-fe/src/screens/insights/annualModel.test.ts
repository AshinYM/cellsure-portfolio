import { describe, expect, test } from 'vitest'
import type { AnnualInsightAccount, AnnualInsightsData } from '../../api/annualInsights'
import { demoCases, fromInsights, methodText, totals } from './annualModel'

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
    expect(repair.flags.map(({ text }) => text)).toEqual(['상습 비용 초과 · 12개월 중 12개월', '제출 계획이 참고 범위 아래 · 12개월'])
    expect(marketing.flags[1]).toEqual({ text: '2027년 계획도 12월 쏠림 · 2.2배', info: true })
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

  test('실적 초과와 참고 범위 밖 제출 계획을 세어 배지와 제목을 만든다', () => {
    const [item] = fromInsights(insights([account()]))
    expect(item.flags).toEqual([
      { text: '상습 계획 초과 · 12개월 중 12개월' },
      { text: '제출 계획이 참고 범위 아래 · 12개월' },
      { text: '검토 중인 제출본 포함', info: true },
    ])
    expect(item.title).toBe('기준선 대비 계획 과소 검토')
  })

  test('반복 원인이 있으면 원인 이름·제안 문장·소명 근거를 쓴다', () => {
    const [item] = fromInsights(insights([account()]))
    expect(item.label).toBe('노후 설비 반복 보수')
    expect(item.advice).toBe('경상 유지보수로 보고 기준선을 다시 잡습니다.')
    expect(item.cites).toEqual([{ ref: 'REF-01', month: '2026-03', quote: '감속기 노후 부품을 교체했습니다.' }])
  })

  test('반복 원인이 없으면 숫자로 제안 문장을 만들고, 기준선이 없으면 이유를 적는다', () => {
    const [item] = fromInsights(insights([account({ baseline: null, baseline_status: 'HISTORY_UNALIGNED', submitted_versions: [] })], false))
    expect(item.label).toBe('상습 계획 초과')
    expect(item.advice).toBe('비교 가능한 최근 12개월 중 12개월 실적이 계획을 넘었습니다.')
    expect(item.baseline).toBeNull()
    expect(totals(item).baseline).toBeNull()
    expect(methodText(item)).toBe('차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.')
  })

  test('기준선 모델에 따라 산출 방식 문구를 고른다', () => {
    expect(methodText(demoCases[0])).toContain('최근 6개월 실적의 중앙값으로 평활화')
    expect(methodText(demoCases[2])).toContain('추세를 그대로 연장한 선형 기준선')
    const [seasonal] = fromInsights(insights([account({ baseline: { ...account().baseline!, model_type: 'OLS_TREND_FOURIER' } })]))
    expect(methodText(seasonal)).toContain('추세와 계절 패턴을 함께 반영')
  })

  test('계획과 실적 차이가 큰 계정부터 보여 준다', () => {
    const small = account({ org_id: 'org-b', org_name: '조직B', history: months(2026).map(month => ({ month, plan: '100', actual: '110' })) })
    expect(fromInsights(insights([small, account()])).map(({ org }) => org)).toEqual(['조직A', '조직B'])
  })
})
