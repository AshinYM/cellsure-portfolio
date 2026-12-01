type History = { month: string; gap: number; similarity: string; source: string }

interface AuditExample {
  id: string
  label: string
  subject: string
  target: number
  unexplained: number
  coverage: number
  claim: string
  finding: string
  reported: string
  amounts: readonly { label: string; value: number }[]
  history: readonly History[]
  questions: readonly string[]
  defects: readonly string[]
}

export const auditExamples: readonly AuditExample[] = [
  {
    id: 'under', label: '과소 소명 · 반복 일회성', subject: '생산1본부 · 수선유지비', target: -260000,
    unexplained: -100000, coverage: 61.5, claim: '일회성', finding: '구조적·경상',
    reported: '2라인 컨베이어 감속기 긴급 교체와 안전 점검 보수 자재비가 집행되었습니다. 당월에 한정된 설비 보수이며 다음 달부터 정상화될 예정이라고 제출했습니다.',
    amounts: [{ label: '감속기 교체', value: 110000 }, { label: '보수 자재비', value: 50000 }],
    history: [
      { month: '2026-03', gap: -180000, similarity: '0.89', source: '노후 감속기 부품을 교체했습니다. (DOC-031)' },
      { month: '2026-06', gap: -210000, similarity: '0.86', source: '컨베이어 구동부를 긴급 보수했습니다. (DOC-064)' },
      { month: '2026-08', gap: -190000, similarity: '0.91', source: '설비 보수 자재를 일회성으로 집행했습니다. (DOC-088)' },
      { month: '2026-10', gap: -260000, similarity: '당월', source: '감속기 교체를 일회성으로 제출했습니다.' },
    ],
    defects: ['미소명 잔액 −100,000', '같은 설비 보수를 반복해서 일회성으로 제출했습니다.'],
    questions: ['미소명 잔액(−100,000)에 해당하는 품목과 비용을 확인해 주세요.', '경상 유지보수나 설비 교체로 전환할 계획이 있는지 회신해 주세요.'],
  },
  {
    id: 'unapproved', label: '논리 결함 · 미승인', subject: '마케팅팀 · 광고선전비', target: -140000,
    unexplained: -140000, coverage: 0, claim: '시점차·이연', finding: '미해소 이월 반복',
    reported: '하반기 브랜드 캠페인의 대행사 선급 정산을 앞당겨 비용이 늘었다고 소명했습니다. 회수 예정월은 기재하지 않았습니다.',
    amounts: [],
    history: [
      { month: '2026-04', gap: -90000, similarity: '0.84', source: '캠페인 선급 정산의 하반기 회수를 제시했습니다. (DOC-042)' },
      { month: '2026-07', gap: -120000, similarity: '0.88', source: '대행사 정산을 조기 집행했으며 상계를 제시했습니다. (DOC-071)' },
      { month: '2026-10', gap: -140000, similarity: '당월', source: '회수 예정월 없이 시점차 소명을 제출했습니다.' },
    ],
    defects: ['정량 근거가 빠져 있습니다.', '이전 이연 건의 회수 실적과 이번 회수 예정월이 필요합니다.'],
    questions: ['광고선전비 차이(−140,000)의 대행사별 정산 금액을 기재해 주세요.', '정확한 회수 예정월과 지난 4월·7월 이연 건의 회수 실적을 회신해 주세요.'],
  },
  {
    id: 'matched', label: '정상 일치', subject: '영업본부 · 제품매출', target: 480000,
    unexplained: 0, coverage: 100, claim: '구조적·경상', finding: '일치',
    reported: '유럽향 신규 OEM 거래처에 조기 선적했고 북미 시장 판매 단가가 올랐습니다.',
    amounts: [{ label: '조기 선적', value: 340000 }, { label: '판매 단가 인상', value: 140000 }],
    history: [], defects: [], questions: [],
  },
]
