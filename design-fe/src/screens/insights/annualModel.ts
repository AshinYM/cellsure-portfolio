// 차년도 계획 제안 한 계정. 시안 합성 예시와 연간 인사이트 응답(FR-E4-01)을 같은 모양으로 바꾼다. 금액은 천원이다.
import type { AnnualHistoryMonth, AnnualInsightAccount, AnnualInsightsData } from '../../api/annualInsights'

export type BaselineModel = 'FALLBACK' | 'LINEAR' | 'SEASONAL'

export interface Flag { text: string; info?: true }
export interface Cite { ref: string; month: string; quote: string; status?: string }

export interface AnnualCase {
  id: string
  /** 선택한 조직·계정의 탐지 패턴 이름 */
  label: string
  org: string
  account: string
  title: string
  /** API의 실적 종료월까지 12개월, 시계열의 각 값과 같은 순서 */
  actualMonths: string[]
  planYear: number
  /** 실제 연월별 확정 실적, 미집계는 null */
  actual: (number | null)[]
  /** 차년도 1~12월 제출 계획, 미제출은 null */
  submitted: (number | null)[]
  baseline: number[] | null
  low: number[] | null
  high: number[] | null
  model: BaselineModel | null
  /** 기준선을 계산하지 못한 이유 */
  baselineNote: string | null
  flags: Flag[]
  advice: string
  cites: Cite[]
}

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0)
const complete = (values: readonly (number | null)[]): values is number[] => values.length === 12 && values.every(value => value !== null)

export function totals(item: AnnualCase) {
  const plan = complete(item.submitted) ? sum(item.submitted) : null
  const baseline = item.baseline ? sum(item.baseline) : null
  const diff = plan !== null && baseline !== null ? plan - baseline : null
  return { plan, baseline, diff, rate: diff !== null && baseline ? diff / baseline * 100 : null }
}

const BASELINE_NOTE: Record<AnnualInsightAccount['baseline_status'], string> = {
  READY: '',
  PLAN_INCOMPLETE: '차년도 월별 계획이 아직 모두 제출되지 않았습니다.',
  HISTORY_UNALIGNED: '차년도 1월과 이어지는 직전 12월 확정 실적이 필요합니다.',
  HISTORY_INCOMPLETE: '기준선을 계산하려면 확정 실적이 최소 6개월 연속으로 필요합니다.',
}

export function methodText(item: AnnualCase): string {
  if (!item.model) return item.baselineNote ?? '기준선을 계산하지 못했습니다.'
  const lead = {
    LINEAR: `최근 확정 실적에 뚜렷한 추세가 있어, 추세를 그대로 연장한 선형 기준선을 썼습니다. 계절 패턴은 확인할 이력(18개월 이상)이 없어 반영하지 않았습니다.`,
    SEASONAL: `누적 확정 실적에서 추세와 계절 패턴을 함께 반영한 기준선입니다.`,
    FALLBACK: `최근 확정 실적에서 뚜렷한 추세나 계절 패턴이 확인되지 않아, 일반적인 상황을 가정하고 최근 6개월 실적의 중앙값으로 평활화한 기준선입니다. 계절 요인이 큰 계정은 평활화하지 않고 따로 표시합니다.`,
  }[item.model]
  return `${lead} 참고 범위는 실적이 이 안에 들어올 가능성이 80%인 구간입니다.`
}

// ---- 시안 합성 예시 -----------------------------------------------------------------
interface DemoSeed {
  id: string; label: string; org: string; account: string; title: string
  actual: number[]; submitted: number[]; model: BaselineModel; base: number | number[]; half: number
  flags: Flag[]; advice: string; cites: Cite[]
}

const seeds: readonly DemoSeed[] = [
  {
    id: 'repair', label: '노후 설비 반복 보수', org: '생산1본부', account: '수선유지비', title: '경상 유지보수 기준선 상향 검토',
    actual: [248, 262, 238, 275, 226, 290, 244, 268, 252, 296, 258, 282],
    submitted: [165, 160, 170, 170, 172, 172, 172, 172, 170, 175, 178, 182],
    model: 'FALLBACK', base: 263, half: 34,
    flags: [{ text: '상습 비용 초과 · 12개월 중 12개월' }, { text: '제출 계획이 참고 범위 아래 · 12개월' }],
    advice: '2026년 12개월 모두 실적이 계획을 넘었고, 2027년 제출 계획도 12개월 모두 참고 범위 아래입니다. 반복되는 설비 보수를 경상 유지보수로 보고 기준선을 다시 잡을 필요가 있습니다.',
    cites: [
      { ref: 'REF-01', month: '2026-03', quote: '2라인 컨베이어 감속기 노후 부품을 교체했습니다.' },
      { ref: 'REF-02', month: '2026-06', quote: '설비 보수 자재를 추가로 집행했습니다.' },
      { ref: 'REF-03', month: '2026-10', quote: '노후 설비 긴급 보수가 반복 발생했습니다.', status: '[미승인]' },
    ],
  },
  {
    id: 'mkt', label: '연말 예산 소진', org: '마케팅팀', account: '광고선전비', title: '분기 균등 배분 및 12월 상한 검토',
    actual: [92, 148, 168, 176, 160, 188, 178, 170, 186, 198, 226, 452],
    submitted: [140, 165, 172, 175, 175, 180, 178, 176, 182, 188, 205, 395],
    model: 'FALLBACK', base: 190, half: 26,
    flags: [{ text: '2026년 12월 실적 = 1~11월 평균의 2.6배' }, { text: '2027년 계획도 12월 쏠림 · 2.2배', info: true }],
    advice: '2026년 12월 집행이 1~11월 월평균의 2.6배로 몰렸습니다. 2027년 제출 계획도 12월이 다른 달의 2.2배입니다. 연말 집중분을 뺀 기준선으로 월별 배분을 다시 검토합니다.',
    cites: [
      { ref: 'REF-01', month: '2026-12', quote: '잔여 브랜드 예산을 연말에 집행했습니다.' },
      { ref: 'REF-02', month: '2026-12', quote: '대행사 정산이 12월로 몰렸습니다.' },
    ],
  },
  {
    id: 'raw', label: '원자재 단가 연동 누락', org: '구매실', account: '원재료비', title: '분기 원재료 단가 범위 반영 검토',
    actual: [1832, 1846, 1858, 1851, 1867, 1872, 1869, 1880, 1876, 1888, 1884, 1892],
    submitted: [1735, 1735, 1740, 1740, 1745, 1745, 1750, 1750, 1750, 1755, 1755, 1760],
    model: 'LINEAR', base: [1898, 1902, 1905, 1909, 1912, 1915, 1918, 1921, 1923, 1926, 1928, 1930], half: 38,
    flags: [{ text: '상습 비용 초과 · 12개월 중 12개월' }, { text: '제출 계획이 참고 범위 아래 · 12개월' }],
    advice: '2026년 12개월 연속 실적이 계획을 넘었고, 소명은 매번 원자재 시세를 원인으로 들었습니다. 2027년 계획 단가에 시세 변동 범위를 반영했는지 분기마다 검토합니다.',
    cites: [
      { ref: 'REF-01', month: '2026-02', quote: '국제 니켈 시세가 계획 단가를 웃돌았습니다.' },
      { ref: 'REF-02', month: '2026-07', quote: '탄산리튬 수입 단가가 올랐습니다.' },
      { ref: 'REF-03', month: '2026-11', quote: '원자재 시세 상승분이 계획에 반영되지 않았습니다.' },
    ],
  },
]

function fromSeed({ base, half, ...seed }: DemoSeed): AnnualCase {
  const baseline = (Array.isArray(base) ? base : Array<number>(12).fill(base)).map(value => value * 1000)
  const bandWidth = half * 1000
  return {
    ...seed, actualMonths: lastTwelveMonths('2026-12'), planYear: 2027, baselineNote: null,
    actual: seed.actual.map(value => value * 1000), submitted: seed.submitted.map(value => value * 1000),
    baseline, low: baseline.map(value => value - bandWidth), high: baseline.map(value => value + bandWidth),
  }
}

// ---- 원장 응답 ---------------------------------------------------------------------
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

export const demoCases: readonly AnnualCase[] = seeds.map(fromSeed)

const MODEL: Record<string, BaselineModel> = {
  OLS_LINEAR_TREND: 'LINEAR', OLS_TREND_FOURIER: 'SEASONAL', FALLBACK_6M_MEDIAN_MAD: 'FALLBACK',
}
const modelOf = (type: string | undefined): BaselineModel | null =>
  !type ? null : MODEL[type] ?? (type.startsWith('FALLBACK') ? 'FALLBACK' : null)

function counts(recent: readonly AnnualHistoryMonth[], low: number[] | null, high: number[] | null, submitted: (number | null)[]) {
  const compared = recent.filter(({ plan, actual }) => plan !== null && actual !== null)
  const over = compared.filter(({ plan, actual }) => Number(actual) > Number(plan)).length
  const under = compared.filter(({ plan, actual }) => Number(actual) < Number(plan)).length
  const below = low ? submitted.filter((value, index) => value !== null && value < low[index]).length : 0
  const above = high ? submitted.filter((value, index) => value !== null && value > high[index]).length : 0
  return { compared: compared.length, over, under, below, above }
}

type Counts = ReturnType<typeof counts>
const HABIT = 9

function flagsOf(account: AnnualInsightAccount, c: Counts): Flag[] {
  return [
    ...(c.over >= HABIT ? [{ text: `상습 계획 초과 · ${c.compared}개월 중 ${c.over}개월` }] : []),
    ...(c.under >= HABIT ? [{ text: `상습 계획 미달 · ${c.compared}개월 중 ${c.under}개월` }] : []),
    ...(c.below ? [{ text: `제출 계획이 참고 범위 아래 · ${c.below}개월` }] : []),
    ...(c.above ? [{ text: `제출 계획이 참고 범위 위 · ${c.above}개월` }] : []),
    ...(account.submitted_versions.some(({ status }) => status === 'PENDING_REVIEW') ? [{ text: '검토 중인 제출본 포함', info: true as const }] : []),
  ]
}

function titleOf(c: Counts) {
  if (c.below >= 6) return '기준선 대비 계획 과소 검토'
  if (c.above >= 6) return '기준선 대비 계획 과다 검토'
  return '차년도 계획 검토'
}

function adviceFallback(c: Counts, planYear: number) {
  const parts = [
    ...(c.over >= HABIT ? [`비교 가능한 최근 ${c.compared}개월 중 ${c.over}개월 실적이 계획을 넘었습니다.`] : []),
    ...(c.under >= HABIT ? [`비교 가능한 최근 ${c.compared}개월 중 ${c.under}개월 실적이 계획에 못 미쳤습니다.`] : []),
    ...(c.below ? [`${planYear}년 제출 계획 중 ${c.below}개월이 참고 범위 아래입니다.`] : []),
    ...(c.above ? [`${planYear}년 제출 계획 중 ${c.above}개월이 참고 범위 위입니다.`] : []),
  ]
  return parts.length ? parts.join(' ') : '실적과 제출 계획에서 눈에 띄는 차이가 없습니다.'
}

function fromAccount(account: AnnualInsightAccount, data: AnnualInsightsData, actualMonths: string[], recent: AnnualHistoryMonth[]): AnnualCase {
  const actualByMonth = new Map(recent.map(({ month, actual }) => [month.slice(0, 7), actual]))
  const planned = new Map(account.submitted.map(({ month, amount }) => [month, amount]))
  const basis = new Map(account.baseline?.months.map(month => [month.year_month, month]))
  const slots = Array.from({ length: 12 }, (_, index) => monthKey(data.plan_year, index))
  const submitted = slots.map(month => amountOf(planned.get(month)))
  const hasBaseline = account.baseline_status === 'READY' && slots.every(month => basis.has(month))
  const pick = (key: 'baseline' | 'lo80' | 'hi80') => hasBaseline ? slots.map(month => Number(basis.get(month)?.[key])) : null
  const [baseline, low, high] = [pick('baseline'), pick('lo80'), pick('hi80')]
  const c = counts(recent, low, high, submitted)
  const causes = data.analysis.recurring_causes.filter(({ org_id, account_code }) => org_id === account.org_id && account_code === account.account_code)
  const advice = data.analysis.advice_items.filter(({ group_key }) => causes.some(cause => cause.group_key === group_key))
  const citeIds = new Set(advice.flatMap(({ citation_ids }) => citation_ids))
  const flags = flagsOf(account, c)
  return {
    id: JSON.stringify([account.org_id, account.account_code]),
    label: causes[0]?.cause_summaries[0] ?? flags[0]?.text.split(' · ')[0] ?? '계획 검토',
    org: account.org_name, account: account.account_name, title: titleOf(c),
    actualMonths, planYear: data.plan_year,
    actual: actualMonths.map(month => amountOf(actualByMonth.get(month))),
    submitted, baseline, low, high,
    model: hasBaseline ? modelOf(account.baseline?.model_type) : null,
    baselineNote: hasBaseline ? null : BASELINE_NOTE[account.baseline_status] || null,
    flags,
    advice: advice.length ? advice.map(({ advice_text }) => advice_text).join(' ') : adviceFallback(c, data.plan_year),
    cites: data.analysis.citations.filter(({ ref_id }) => citeIds.has(ref_id))
      .map(({ ref_id, year_month, evidence_quote }) => ({ ref: ref_id, month: year_month, quote: evidence_quote })),
  }
}

const deviation = (recent: AnnualHistoryMonth[]) => recent
  .reduce((total, { plan, actual }) => plan === null || actual === null ? total : total + Math.abs(Number(actual) - Number(plan)), 0)

/** 계획과 실적 차이의 절댓값 합계가 큰 계정부터 */
export function fromInsights(data: AnnualInsightsData): AnnualCase[] {
  const actualMonths = lastTwelveMonths(data.end_month)
  const monthSet = new Set(actualMonths)
  return data.accounts
    .map(account => {
      const recent = account.history.filter(({ month }) => monthSet.has(month.slice(0, 7)))
      return { account, recent, deviation: deviation(recent) }
    })
    .sort((a, b) => b.deviation - a.deviation)
    .map(({ account, recent }) => fromAccount(account, data, actualMonths, recent))
}
