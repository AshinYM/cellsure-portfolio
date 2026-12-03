// 소명 검증 시안(12/2)의 합성 예시. 금액은 백만원이고 부호는 손익 영향 기준이다(비용 초과 = −).
import type { ApprovalStatus } from '../../api/explanationAudits'

export interface DemoAudit {
  id: string
  org: string
  account: string
  status: ApprovalStatus
  gap: number
  nature: string
  text: string
  items: readonly { raw: string; value: number }[]
  defects: readonly string[]
}

export const demoAudits: readonly DemoAudit[] = [
  {
    id: 'mkt', org: '마케팅팀', account: '광고선전비', status: 'UNAPPROVED', gap: -140, nature: '시점차·이연',
    text: '하반기 브랜드 캠페인 대행사 선급 정산을 앞당겨 집행했습니다. 집행분은 이후 월 비용에서 조정될 예정입니다.',
    items: [], defects: ['MISSING_RECOVERY_MONTH'],
  },
  {
    id: 'repair', org: '생산1본부', account: '수선유지비', status: 'UNAPPROVED', gap: -260, nature: '일회성',
    text: '2라인 컨베이어 감속기 긴급 교체(1.1억원)와 안전 점검 보수 자재비(5천만원)가 집행되었습니다. 당월에 한정된 설비 보수이며 다음 달부터 정상화될 예정입니다.',
    items: [{ raw: '2라인 컨베이어 감속기 긴급 교체(1.1억원)', value: -110 }, { raw: '안전 점검 보수 자재비(5천만원)', value: -50 }], defects: [],
  },
  {
    id: 'fee', org: '경영지원본부', account: '지급수수료', status: 'REJECTED', gap: -60, nature: '일회성',
    text: '법무 자문 수수료 5천만원과 회계 감사 추가 보수 4천만원이 발생했습니다.',
    items: [{ raw: '법무 자문 수수료 5천만원', value: -50 }, { raw: '회계 감사 추가 보수 4천만원', value: -40 }], defects: [],
  },
  {
    id: 'outsrc', org: '생산2본부', account: '외주가공비', status: 'UNAPPROVED', gap: -510, nature: '판단불가',
    text: '대외 여건 변화 등 기타 내부 이슈로 외주가공비가 5.1억원 늘었습니다.',
    items: [{ raw: '외주가공비가 5.1억원 늘었습니다', value: -510 }], defects: ['원인불명_추상표현'],
  },
  {
    id: 'promo', org: '영업2팀', account: '판매촉진비', status: 'UNAPPROVED', gap: -45, nature: '판단불가',
    text: '판매촉진비가 계획 대비 4,500만원 증가했습니다.',
    items: [{ raw: '판매촉진비가 계획 대비 4,500만원 증가', value: -45 }], defects: ['동어반복_단순재진술'],
  },
  {
    id: 'sales', org: '영업본부', account: '제품매출', status: 'APPROVED', gap: 480, nature: '구조적·경상',
    text: '유럽향 신규 OEM 거래처에 조기 선적했고(3.4억원) 북미 시장 판매 단가가 올랐습니다(1.4억원).',
    items: [{ raw: '유럽향 신규 OEM 거래처에 조기 선적했고(3.4억원)', value: 340 }, { raw: '북미 시장 판매 단가가 올랐습니다(1.4억원)', value: 140 }], defects: [],
  },
]
