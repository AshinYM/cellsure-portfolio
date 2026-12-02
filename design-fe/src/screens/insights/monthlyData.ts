// 시연 검토용 합성 스냅샷. 금액은 처음부터 천원 단위의 정수로 저장한다.
export const monthlyTrend = [
  { month: '2025-11', plan: 8000000, actual: 8100000 },
  { month: '2025-12', plan: 8200000, actual: 8400000 },
  { month: '2026-01', plan: 7600000, actual: 7500000 },
  { month: '2026-02', plan: 7800000, actual: 7900000 },
  { month: '2026-03', plan: 8100000, actual: 8200000 },
  { month: '2026-04', plan: 8200000, actual: 8300000 },
  { month: '2026-05', plan: 8300000, actual: null },
  { month: '2026-06', plan: 8400000, actual: 8500000 },
  { month: '2026-07', plan: 8300000, actual: 8400000 },
  { month: '2026-08', plan: 8400000, actual: 7900000 },
  { month: '2026-09', plan: 8400000, actual: 7670000 },
  { month: '2026-10', plan: 8400000, actual: 6980000 },
] as const

export const currentMonth = monthlyTrend[11]

export const accounts = [
  { id: 'materials', org: '생산1본부', account: '원재료비', driver: '원재료비', actual: 14240000, gap: -1240000, rate: '-0.095', reason: '원자재 국제시세가 상승해 생산1본부의 원재료비가 늘었습니다.' },
  { id: 'outsource', org: '생산2본부', account: '외주가공비', driver: '외주가공', actual: 5810000, gap: -510000, rate: '-0.096', reason: '생산2본부의 외주가공비가 계획을 초과했습니다.' },
  { id: 'sales', org: '영업본부', account: '제품매출', driver: '매출물량', actual: 48250000, gap: 480000, rate: '0.018', reason: '유럽향 신규 OEM 물량을 앞당겨 선적해 제품매출이 계획을 웃돌았습니다.' },
  { id: 'admin', org: '경영지원', account: '판매관리비', driver: '판관비', actual: 6620000, gap: 230000, rate: '0.034', reason: '브랜드 캠페인 집행이 11월로 미뤄지면서 당월 판매관리비가 줄었습니다.' },
  { id: 'other', org: '기타 6개 조직', account: '중요성 미만 합계', driver: '기타', actual: 7480000, gap: -380000, rate: '-0.021', reason: '중요성 기준에 미달한 6개 조직의 차이를 합산한 값입니다.' },
] as const

const dayGap = -360000
export function driverSteps(adjusted: boolean) {
  const ordered = [accounts[2], accounts[0], accounts[1], accounts[3], accounts[4]]
  const contributions: { label: string; gap: number; reason: string }[] = ordered.map(({ id, driver, gap, reason }) => adjusted && id === 'other'
    ? { label: driver, gap: gap - dayGap, reason: '영업일수 차이를 별도로 분리한 뒤 기타 조직에 남은 차이입니다.' }
    : { label: driver, gap, reason })
  if (adjusted) contributions.unshift({ label: '영업일 −1일', gap: dayGap, reason: '계획 대비 영업일이 하루 적었습니다.' })
  let total: number = currentMonth.plan
  const steps = contributions.map(item => {
    const before = total
    total += item.gap
    return { ...item, before, total }
  })
  const baseline = currentMonth.plan + (adjusted ? dayGap : 0)
  return {
    baseline,
    steps: [
      { label: '계획', total: currentMonth.plan, before: null, gap: null, reason: '10월 계획 영업이익입니다.' },
      ...steps,
      { label: '실적', total: currentMonth.actual, before: null, gap: null, reason: '가장 큰 하락 요인은 원재료비 증가입니다.' },
    ],
  }
}
