import type { AnnualInsightAccount, AnnualInsightsData } from '../../api/annualInsights'

type BaselineModel = 'FALLBACK' | 'LINEAR' | 'SEASONAL'
type BaselineStatus = AnnualInsightAccount['baseline_status']
type SubmissionStatus = 'APPROVED' | 'PENDING_REVIEW' | 'MIXED' | 'NOT_SUBMITTED' | 'UNKNOWN'
type Cite = { ref: string; month: string; quote: string }
type RecurringCause = { id: string; summary: string; repeatMonths: number; advice: string[]; cites: Cite[] }

export interface AnnualCase {
  id: string
  orgId: string
  org: string
  account: string
  actualMonths: string[]
  planYear: number
  actual: (number | null)[]
  submitted: (number | null)[]
  baseline: number[] | null
  low: number[] | null
  high: number[] | null
  model: BaselineModel | null
  baselineStatus: BaselineStatus
  baselineNotice?: string
  submissionStatus: SubmissionStatus
  historicalDeviation: number
  historicalPattern?: string
  causes: RecurringCause[]
}

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0)
const complete = (values: readonly (number | null)[]): values is number[] =>
  values.length === 12 && values.every(value => value !== null)

export function totals(item: AnnualCase) {
  const plan = complete(item.submitted) ? sum(item.submitted) : null
  const baseline = item.baseline ? sum(item.baseline) : null
  const diff = plan !== null && baseline !== null ? plan - baseline : null
  return { plan, baseline, diff, rate: diff !== null && baseline ? diff / Math.abs(baseline) * 100 : null }
}

const BASELINE_STATUS: Record<BaselineStatus, { label: string; detail: string }> = {
  READY: { label: '기준선 없음', detail: '비교할 수 있는 월별 기준선이 없습니다.' },
  PLAN_INCOMPLETE: { label: '계획 제출 미완료', detail: '차년도 12개월 계획이 모두 제출되면 기준선을 비교할 수 있습니다.' },
  HISTORY_UNALIGNED: { label: '12월 확정 실적 필요', detail: '차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.' },
  HISTORY_INCOMPLETE: { label: '확정 실적 이력 부족', detail: '기준선을 계산하려면 확정 실적이 최소 6개월 연속으로 필요합니다.' },
}

export const baselineLabel = (item: AnnualCase) => BASELINE_STATUS[item.baselineStatus].label

export const submissionLabel = (item: AnnualCase) => ({
  APPROVED: '승인본',
  PENDING_REVIEW: '검토 중',
  MIXED: '승인·검토 중',
  NOT_SUBMITTED: '미제출',
  UNKNOWN: '상태 미확인',
})[item.submissionStatus]

export function methodText(item: AnnualCase): string {
  if (!item.baseline) return BASELINE_STATUS[item.baselineStatus].detail
  const method = item.model && {
    LINEAR: '최근 확정 실적의 추세를 연장한 선형 기준선입니다.',
    SEASONAL: '누적 확정 실적의 추세와 계절 패턴을 함께 반영한 기준선입니다.',
    FALLBACK: '최근 6개월 실적의 중앙값으로 평활화한 기준선입니다.',
  }[item.model]
  return method ?? '과거 확정 실적으로 산출한 통계 기준선입니다.'
}

export function outsideMonths({ baseline, low, high, submitted }: AnnualCase) {
  if (!baseline || !low || !high || !complete(submitted)) return null
  return submitted.flatMap((plan, index) => {
    const direction = plan < low[index] ? '하회' : plan > high[index] ? '상회' : null
    if (!direction) return []
    const distance = direction === '하회' ? low[index] - plan : plan - high[index]
    return [{ month: index + 1, plan, baseline: baseline[index], low: low[index], high: high[index], direction, distance }]
  }).sort((a, b) => b.distance - a.distance || a.month - b.month)
}

export function rankForReview(items: readonly AnnualCase[]) {
  return items.map(item => ({ item, amounts: totals(item), departures: outsideMonths(item) }))
    .sort((a, b) =>
      Number(a.departures === null) - Number(b.departures === null) ||
      (b.departures?.length ?? 0) - (a.departures?.length ?? 0) ||
      Math.abs(b.amounts.diff ?? 0) - Math.abs(a.amounts.diff ?? 0) ||
      b.item.historicalDeviation - a.item.historicalDeviation,
    )
}

export type AnnualReviewRow = ReturnType<typeof rankForReview>[number]

const amountOf = (thousand: string | null | undefined) => thousand == null ? null : Number(thousand)
const monthKey = (year: number, index: number) => `${year}-${String(index + 1).padStart(2, '0')}`

function lastTwelveMonths(endMonth: string): string[] {
  const [year, month] = endMonth.slice(0, 7).split('-').map(Number)
  const firstMonth = year * 12 + month - 12
  return Array.from({ length: 12 }, (_, index) => {
    const slot = firstMonth + index
    return monthKey(Math.floor(slot / 12), slot % 12)
  })
}

const MODEL: Record<string, BaselineModel> = {
  OLS_LINEAR_TREND: 'LINEAR', OLS_TREND_FOURIER: 'SEASONAL', FALLBACK_6M_MEDIAN_MAD: 'FALLBACK',
}

function submissionStatus(account: AnnualInsightAccount): SubmissionStatus {
  const statuses = new Set(account.submitted_versions.map(({ status }) => status))
  if (statuses.has('APPROVED') && statuses.has('PENDING_REVIEW')) return 'MIXED'
  if (statuses.has('PENDING_REVIEW')) return 'PENDING_REVIEW'
  if (statuses.has('APPROVED')) return 'APPROVED'
  return account.submitted.length ? 'UNKNOWN' : 'NOT_SUBMITTED'
}

function historyReview(recent: AnnualInsightAccount['history']) {
  const differences = recent.flatMap(({ plan, actual }) =>
    plan === null || actual === null ? [] : [Number(actual) - Number(plan)],
  )
  const above = differences.filter(value => value > 0).length
  const below = differences.filter(value => value < 0).length
  const historicalPattern = above >= 9 || below >= 9
    ? `비교 가능한 ${differences.length}개월 중 ${Math.max(above, below)}개월에서 확정 실적이 기존 계획을 ${above >= 9 ? '웃돌았습니다' : '밑돌았습니다'}.`
    : undefined
  return { historicalDeviation: sum(differences.map(Math.abs)), historicalPattern }
}

function recurringCauses(account: AnnualInsightAccount, analysis: AnnualInsightsData['analysis']): RecurringCause[] {
  return analysis.recurring_causes
    .filter(({ org_id, account_code }) => org_id === account.org_id && account_code === account.account_code)
    .map(cause => {
      const advice = analysis.advice_items.filter(({ group_key }) => group_key === cause.group_key)
      const citeIds = new Set(advice.flatMap(({ citation_ids }) => citation_ids))
      return {
        id: cause.group_key,
        summary: cause.cause_summaries.find(Boolean) ?? '반복 소명',
        repeatMonths: cause.repeat_month_count,
        advice: advice.map(({ advice_text }) => advice_text),
        cites: analysis.citations.filter(({ ref_id }) => citeIds.has(ref_id))
          .map(({ ref_id, year_month, evidence_quote }) => ({ ref: ref_id, month: year_month, quote: evidence_quote })),
      }
    })
}

function fromAccount(account: AnnualInsightAccount, data: AnnualInsightsData, actualMonths: string[]): AnnualCase {
  const actualMonthsSet = new Set(actualMonths)
  const recent = account.history.filter(({ month }) => actualMonthsSet.has(month.slice(0, 7)))
  const actualByMonth = new Map(recent.map(({ month, actual }) => [month.slice(0, 7), actual]))
  const planned = new Map(account.submitted.map(({ month, amount }) => [month, amount]))
  const basis = new Map(account.baseline?.months.map(month => [month.year_month, month]))
  const slots = Array.from({ length: 12 }, (_, index) => monthKey(data.plan_year, index))
  const hasBaseline = account.baseline_status === 'READY' && slots.every(month => basis.has(month))
  const pick = (key: 'baseline' | 'lo80' | 'hi80') => hasBaseline ? slots.map(month => Number(basis.get(month)?.[key])) : null
  return {
    id: JSON.stringify([account.org_id, account.account_code]),
    orgId: account.org_id, org: account.org_name, account: account.account_name,
    actualMonths, planYear: data.plan_year,
    actual: actualMonths.map(month => amountOf(actualByMonth.get(month))),
    submitted: slots.map(month => amountOf(planned.get(month))),
    baseline: pick('baseline'), low: pick('lo80'), high: pick('hi80'),
    model: hasBaseline ? MODEL[account.baseline?.model_type ?? ''] ?? null : null,
    baselineStatus: account.baseline_status,
    baselineNotice: hasBaseline && account.baseline?.is_synthetic_data ? account.baseline.synthetic_notice : undefined,
    submissionStatus: submissionStatus(account),
    ...historyReview(recent),
    causes: recurringCauses(account, data.analysis),
  }
}

export function fromInsights(data: AnnualInsightsData): AnnualCase[] {
  const actualMonths = lastTwelveMonths(data.end_month)
  return data.accounts.map(account => fromAccount(account, data, actualMonths))
}

// 화면 시연에만 쓰는 금액과 소명. 실제 조회 결과와 같은 단위(천원)로 변환한다.
type DemoSeed = Pick<AnnualCase, 'id' | 'org' | 'account' | 'actual' | 'submitted' | 'model' | 'submissionStatus' | 'causes'> &
  { base: number | number[]; half: number }

const seeds: DemoSeed[] = [
  {
    id: 'repair', org: '생산1본부', account: '수선유지비', submissionStatus: 'PENDING_REVIEW',
    actual: [248, 262, 238, 275, 226, 290, 244, 268, 252, 296, 258, 282],
    submitted: [165, 160, 170, 170, 172, 172, 172, 172, 170, 175, 178, 182],
    model: 'FALLBACK', base: 263, half: 34,
    causes: [{ id: 'repair-cause', summary: '설비 유지보수 지출 반복', repeatMonths: 2,
      advice: ['제출 계획에 평년 유지보수비와 일회성 교체비를 구분해 반영했는지 확인하세요.'],
      cites: [
        { ref: 'REF-01', month: '2026-03', quote: '2라인 컨베이어 감속기 노후 부품을 교체했습니다.' },
        { ref: 'REF-02', month: '2026-06', quote: '설비 보수 자재를 추가로 집행했습니다.' },
      ] }],
  },
  {
    id: 'mkt', org: '마케팅팀', account: '광고선전비', submissionStatus: 'APPROVED',
    actual: [92, 148, 168, 176, 160, 188, 178, 170, 186, 198, 226, 452],
    submitted: [140, 165, 172, 175, 175, 180, 178, 176, 182, 188, 205, 395],
    model: 'FALLBACK', base: 190, half: 26,
    causes: [{ id: 'mkt-cause', summary: '연말 예산 집행 집중', repeatMonths: 2,
      advice: ['연말 집행 집중이 차년도에도 반복되는지 확인하고, 분기별 배분 가정을 검토하세요.'],
      cites: [
        { ref: 'REF-01', month: '2026-11', quote: '잔여 브랜드 예산을 연말에 집행하기로 했습니다.' },
        { ref: 'REF-02', month: '2026-12', quote: '대행사 정산이 12월로 몰렸습니다.' },
      ] }],
  },
  {
    id: 'raw', org: '구매실', account: '원재료비', submissionStatus: 'MIXED',
    actual: [1832, 1846, 1858, 1851, 1867, 1872, 1869, 1880, 1876, 1888, 1884, 1892],
    submitted: [1735, 1735, 1740, 1740, 1745, 1745, 1750, 1750, 1750, 1755, 1755, 1760],
    model: 'LINEAR', base: [1898, 1902, 1905, 1909, 1912, 1915, 1918, 1921, 1923, 1926, 1928, 1930], half: 38,
    causes: [{ id: 'raw-cause', summary: '원재료 단가 상승', repeatMonths: 3,
      advice: ['제출안의 단가·물량 가정과 산정 근거를 확인하세요.'],
      cites: [
        { ref: 'REF-01', month: '2026-02', quote: '국제 니켈 시세가 계획 단가를 웃돌았습니다.' },
        { ref: 'REF-02', month: '2026-07', quote: '탄산리튬 수입 단가가 올랐습니다.' },
        { ref: 'REF-03', month: '2026-11', quote: '원자재 시세 상승분이 계획에 반영되지 않았습니다.' },
      ] }],
  },
]

function fromSeed({ base, half, ...seed }: DemoSeed): AnnualCase {
  const baseline = (Array.isArray(base) ? base : Array<number>(12).fill(base)).map(value => value * 1000)
  const inThousands = (value: number | null) => value === null ? null : value * 1000
  return {
    ...seed, orgId: seed.id, actualMonths: lastTwelveMonths('2026-12'), planYear: 2027,
    actual: seed.actual.map(inThousands), submitted: seed.submitted.map(inThousands),
    baseline, low: baseline.map(value => value - half * 1000), high: baseline.map(value => value + half * 1000),
    baselineStatus: 'READY', historicalDeviation: 0,
  }
}

export const demoCases: readonly AnnualCase[] = seeds.map(fromSeed)
