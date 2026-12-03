// 전사 월간 리포트 시안(12/2)의 합성 스냅샷. 금액은 백만원 정수다. 실제 응답 API(AI/Data M-1)가 나오면 교체한다.
export type Kind = 'rev' | 'cost'
export type Metric = Kind | 'op'

export const YEAR = 2026
/** 마감월 위치(0 = 1월). 10월 마감이다. */
export const CURRENT = 9
const SEASON = [0.93, 0.9, 0.98, 0.97, 1, 1.01, 0.99, 1, 1, 1] as const

// S02 등록의 합성 조직 구분 A~E를 사용한다. 금액은 이 화면의 예시다.
type DemoOrganization = 'A' | 'B' | 'C' | 'D' | 'E'

interface RowSeed {
  id: string
  org: DemoOrganization
  account: string
  kind: Kind
  plan: number
  actual: number
  /** 1~9월 실적이 계획에서 벗어난 비율 */
  deviation: readonly number[]
  /** 전년 실적 ÷ 계획 */
  priorYear: number
}

const seeds: readonly RowSeed[] = [
  { id: 'rev', org: 'A', account: '제품매출', kind: 'rev', plan: 47770, actual: 48250, deviation: [0.012, 0.02, 0.01, 0.015, -0.005, 0.01, 0.012, 0.004, 0.006], priorYear: 0.94 },
  { id: 'm1', org: 'B', account: '원재료비', kind: 'cost', plan: 8200, actual: 9100, deviation: [0.005, -0.01, 0, 0.02, 0.01, 0.015, 0.01, 0.025, 0.04], priorYear: 0.9 },
  { id: 'm2', org: 'C', account: '원재료비', kind: 'cost', plan: 4800, actual: 5140, deviation: [0, 0.005, -0.005, 0.01, 0.01, 0.01, 0, 0.015, 0.02], priorYear: 0.9 },
  { id: 'os', org: 'C', account: '외주가공비', kind: 'cost', plan: 5300, actual: 5810, deviation: [0.01, 0, 0.02, -0.01, 0, 0.02, 0.01, 0.02, 0.03], priorYear: 0.95 },
  { id: 'sga', org: 'D', account: '판매관리비', kind: 'cost', plan: 6850, actual: 6620, deviation: [-0.02, 0.01, -0.01, 0, -0.015, 0.01, 0, 0.01, 0.005], priorYear: 0.96 },
  { id: 'etc', org: 'E', account: '기타 영업비용', kind: 'cost', plan: 14220, actual: 14600, deviation: [0, 0.01, 0, -0.01, 0, 0.01, 0.005, 0.01, 0.015], priorYear: 0.95 },
]

export interface Row extends Omit<RowSeed, 'deviation' | 'priorYear'> {
  /** 1월~마감월 계획·실적·전년 실적 */
  plans: readonly number[]
  actuals: readonly number[]
  priors: readonly number[]
  /** 영업이익 영향: 매출은 실적 − 계획, 비용은 계획 − 실적 */
  impact: number
}

function toRow({ deviation, priorYear, ...seed }: RowSeed): Row {
  const plans = SEASON.map((season, index) => index === CURRENT ? seed.plan : Math.round(seed.plan * season))
  const actuals = plans.map((plan, index) => index < CURRENT ? Math.round(plan * (1 + deviation[index])) : seed.actual)
  const priors = plans.map(plan => Math.round(plan * priorYear))
  const impact = seed.kind === 'rev' ? seed.actual - seed.plan : seed.plan - seed.actual
  return { ...seed, plans, actuals, priors, impact }
}

export const rows: readonly Row[] = seeds.map(toRow)

export interface Cause {
  id: string
  label: string
  detail: string
  docs: string
  tag: string
  /** 원인 상세에 태그와 함께 보이는 표식(예: 공통 원인, 시점차 이연) */
  badges?: readonly string[]
}

export const causes: readonly Cause[] = [
  { id: 'c1', label: '니켈·리튬 국제시세 상승', detail: '니켈·탄산리튬 단가가 계획 대비 약 12% 올라 조직B와 조직C의 원재료 매입단가가 함께 올랐습니다.', docs: 'DOC-104, DOC-107', tag: '외부 요인' },
  { id: 'c2', label: '1라인 수율 저하', detail: '전극 코팅 불량률이 2.1%에서 3.4%로 올라 원재료를 추가로 투입했습니다.', docs: 'DOC-112', tag: '내부 요인' },
  { id: 'c3', label: '유럽 OEM 물량 조기 수주', detail: '유럽향 OEM 물량을 앞당겨 선적해 매출이 늘었고, 자체 생산능력을 넘는 물량은 외주 가공으로 처리해 외주가공비도 함께 늘었습니다.', docs: 'DOC-119, DOC-121', tag: '매출·비용 동시' },
  { id: 'c4', label: '외주 가공 단가 재계약', detail: '협력사 가공 단가를 9월에 재계약하면서 10월부터 단가가 올랐습니다.', docs: 'DOC-123', tag: '구조적' },
  { id: 'c5', label: '브랜드 캠페인 11월 이연', detail: '10월 예정이던 캠페인 집행이 11월로 밀렸습니다. 11월에 같은 금액이 집행될 예정이라 일시적인 절감입니다.', docs: 'DOC-125', tag: '시점 차이' },
  { id: 'c6', label: '기타 (중요성 기준 미만)', detail: '조직E에서 건별 중요성 기준에 못 미치는 차이를 합친 금액입니다.', docs: '—', tag: '합산' },
]

/** 소명서 한 건 = (원인, 조직·계정 줄, 영업이익 영향 금액). 줄마다 합계가 그 줄의 영업이익 영향과 같다. */
export interface Link { cause: string; row: string; value: number }

export const links: readonly Link[] = [
  { cause: 'c1', row: 'm1', value: -700 }, { cause: 'c1', row: 'm2', value: -340 },
  { cause: 'c2', row: 'm1', value: -200 },
  { cause: 'c3', row: 'rev', value: 480 }, { cause: 'c3', row: 'os', value: -310 },
  { cause: 'c4', row: 'os', value: -200 },
  { cause: 'c5', row: 'sga', value: 230 },
  { cause: 'c6', row: 'etc', value: -380 },
]
