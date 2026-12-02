// FR-E4-01 화면 검토용 합성 스냅샷. 금액은 모두 천원 단위다.
export const annualPeriod = { actualStart: '2025-11', actualEnd: '2026-10', planYear: 2027 } as const
const annualExamples = [
  {
    id: 'maintenance', org: '생산1본부', account: '수선유지비',
    action: '경상 유지보수 예산 증액 검토',
    adjustments: { oneOff: -220000, timing: -100000, workdays: -30000 },
    past: [180000, 190000, 240000, 200000, 210000, 260000, 220000, 250000, 230000, 290000, 310000, 360000],
    pastPlan: [180000, 190000, 210000, 190000, 200000, 220000, 200000, 210000, 210000, 220000, 230000, 240000],
    baseline: [210000, 200000, 220000, 210000, 220000, 220000, 220000, 220000, 210000, 220000, 220000, 220000],
    submitted: [150000, 150000, 160000, 160000, 160000, 160000, 160000, 160000, 160000, 160000, 170000, 180000],
    halfBand: 35000, model: '추세와 계절성을 반영한 기준선',
    cause: '설비 부품 교체와 보수 자재 지출이 여러 달에 반복됐습니다.',
    advice: '정기 보수는 경상 예산에 반영하고, 교체·증설 등 일회성 집행은 별도 편성할지 검토하세요.',
    evidence: [
      { id: 'DOC-031', month: '2026-06', detail: '감속기 노후 부품 교체 소명' },
      { id: 'DOC-088', month: '2026-10', detail: '설비 보수 자재 추가 집행' },
    ],
  },
  {
    id: 'marketing', org: '마케팅팀', account: '광고선전비',
    action: '12월 편성 근거와 월별 배분 검토',
    adjustments: { oneOff: -50000, timing: -190000, workdays: -20000 },
    past: [90000, 150000, 170000, 180000, 160000, 190000, 180000, 170000, 190000, 200000, 230000, 450000],
    pastPlan: [170000, 170000, 170000, 170000, 170000, 170000, 170000, 170000, 170000, 180000, 180000, 180000],
    baseline: [170000, 170000, 180000, 180000, 180000, 180000, 180000, 180000, 170000, 180000, 180000, 180000],
    submitted: [100000, 160000, 180000, 180000, 180000, 180000, 180000, 180000, 180000, 190000, 200000, 380000],
    halfBand: 40000, model: '중앙값과 편차를 활용한 참고 범위',
    cause: '일부 캠페인과 대행사 정산이 특정 월에 겹쳤습니다.',
    advice: '캠페인 일정과 정산 시점을 기준으로 월별 예산을 재배분하고, 12월 집중 편성의 근거를 확인하세요.',
    evidence: [
      { id: 'DOC-012', month: '2026-10', detail: '잔여 브랜드 예산 집중 집행' },
      { id: 'DOC-071', month: '2026-08', detail: '대행사 정산 이연' },
    ],
  },
  {
    id: 'procurement', org: '구매실', account: '원재료비',
    action: '분기 원재료 단가 범위 반영 검토',
    adjustments: { oneOff: -500000, timing: -150000, workdays: -180000 },
    past: [1750000, 1800000, 1860000, 1910000, 1890000, 1950000, 1980000, 1920000, 1940000, 1990000, 1840000, 1820000],
    pastPlan: [1700000, 1700000, 1750000, 1750000, 1750000, 1750000, 1750000, 1750000, 1750000, 1750000, 1750000, 1750000],
    baseline: [1820000, 1800000, 1840000, 1840000, 1850000, 1850000, 1850000, 1850000, 1820000, 1850000, 1830000, 1820000],
    submitted: [1600000, 1600000, 1600000, 1620000, 1620000, 1620000, 1620000, 1620000, 1620000, 1650000, 1650000, 1650000],
    halfBand: 120000, model: '과거 추세를 활용한 선형 기준선',
    cause: '고정 계획 단가에 시세 상승분이 반영되지 않아 원재료비가 반복적으로 계획을 웃돌았습니다.',
    advice: '예상 구매량과 단가 가정을 확인하고, 분기별 단가 재검토 시점과 가격 변동분의 예산 반영 방식을 정하세요.',
    evidence: [
      { id: 'DOC-101', month: '2026-05', detail: '원재료 매입 단가 상승분 소명' },
      { id: 'DOC-104', month: '2026-08', detail: '국제시세 상승에 따른 원재료비 차이' },
    ],
  },
] as const

export type AnnualSample = (typeof annualExamples)[number]

export function planRangeStatus(submitted: number, baseline: number, halfBand: number) {
  if (submitted < baseline - halfBand) return 'below'
  if (submitted > baseline + halfBand) return 'above'
  return 'within'
}

const sum = (values: readonly number[]) => values.reduce((total, value) => total + value, 0)

function reviewAnnualPlan(sample: AnnualSample) {
  const historicalActual = sum(sample.past)
  const historicalPlan = sum(sample.pastPlan)
  const submitted = sum(sample.submitted)
  const baseline = sum(sample.baseline)
  const gaps = sample.submitted.map((value, index) => value - sample.baseline[index])
  const statuses = sample.submitted.map((value, index) => planRangeStatus(value, sample.baseline[index], sample.halfBand))
  const aboveRange = statuses.filter((status) => status === 'above').length
  const belowRange = statuses.filter((status) => status === 'below').length
  return {
    sample, historicalActual, historicalPlan, submitted, baseline,
    historicalDifference: historicalActual - historicalPlan,
    historicalOverMonths: sample.past.filter((value, index) => value > sample.pastPlan[index]).length,
    planDifference: submitted - baseline, aboveRange, belowRange,
    monthlyDeviation: sum(gaps.map((gap) => Math.abs(gap))),
  }
}

export type AnnualReview = ReturnType<typeof reviewAnnualPlan>

export const annualReviews = annualExamples.map(reviewAnnualPlan).sort((a, b) => b.monthlyDeviation - a.monthlyDeviation)
