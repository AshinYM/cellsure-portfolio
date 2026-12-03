import { describe, expect, test } from 'vitest'
import type { ExplanationAuditReport } from '../../api/explanationAudits'
import { demoRows, fromReport, millions, shortLabel } from './auditModel'

const report = (overrides: Partial<ExplanationAuditReport> = {}): ExplanationAuditReport => ({
  doc_id: 'doc-1', org_id: 'org-a', org_name: '조직A', account_code: '5100', account_name: '수선유지비',
  sheet_type: 'OPEX', year_month: '2026-09', approval_status: 'UNAPPROVED',
  mentioned_items: [
    { raw_text: '감속기 긴급 교체(1.1억원)', is_duplicate_or_subtotal: false, normalized_krw_thousand: 110000 },
    { raw_text: '보수 자재비 합계(1.6억원)', is_duplicate_or_subtotal: true, normalized_krw_thousand: 160000 },
    { raw_text: '보수 자재비(5천만원)', is_duplicate_or_subtotal: false, normalized_krw_thousand: 50000 },
  ],
  reconciliation: { target_gap: 260000, explained_sum: 160000, unexplained_gap: 100000, coverage_rate: '0.6154', status: 'UNDER_EXPLAINED' },
  audit: { claimed_nature: '일회성' },
  detected_defects: ['MISSING_RECOVERY_MONTH'],
  followup_questions: ['[금액 미소명] 실제 갭 2.6억원 중 1.6억원만 소명되었습니다.'],
  ...overrides,
})

describe('소명 검증 대기열', () => {
  test('합성 예시는 확인 필요 줄을 미확인 금액이 큰 순으로 두고 정상 일치는 맨 뒤에 둔다', () => {
    expect(demoRows.map(({ org, account }) => `${org} · ${account}`)).toEqual([
      '마케팅팀 · 광고선전비', '생산1본부 · 수선유지비', '경영지원본부 · 지급수수료',
      '생산2본부 · 외주가공비', '영업2팀 · 판매촉진비', '영업본부 · 제품매출',
    ])
    expect(demoRows[0].badges).toEqual(['금액 미기재', '반영 예정월 없음'])
    expect(demoRows.filter(({ ok }) => ok)).toHaveLength(1)
  })

  test('합성 예시의 소명 초과는 확인 비율 150%와 금액 초과 질문을 만든다', () => {
    const fee = demoRows.find(({ account }) => account === '지급수수료')
    expect(fee?.coverage).toBe(150)
    expect(fee?.badges).toEqual(['소명 금액 초과'])
    expect(fee?.questions[0]).toContain('[금액 초과] 소명 합계(−90백만원)가 실제 갭(−60백만원)을 30백만원 초과합니다.')
  })

  test('비용 계정 응답은 천원을 백만원으로 바꾸고 부호를 손익 영향 기준으로 뒤집는다', () => {
    const row = fromReport(report(), '원문')
    expect([row.gap, row.explained, row.unexplained]).toEqual([-260, -160, -100])
    expect(row.coverage).toBeCloseTo(61.54)
    expect(row.items.map(({ value }) => value)).toEqual([-110, -50])
    expect(row.badges).toEqual(['미확인 금액 있음', '반영 예정월 없음'])
    expect(row.questions).toEqual(['[금액 미소명] 실제 갭 2.6억원 중 1.6억원만 소명되었습니다.'])
    expect(row.ok).toBe(false)
  })

  test('매출 계정은 부호를 그대로 두고, 일치하고 결함이 없으면 정상 일치다', () => {
    const row = fromReport(report({
      sheet_type: 'REVENUE', detected_defects: [], followup_questions: [],
      reconciliation: { target_gap: 480000, explained_sum: 480000, unexplained_gap: 0, coverage_rate: '1', status: 'MATCHED' },
    }), '원문')
    expect([row.gap, row.unexplained, row.coverage]).toEqual([480, 0, 100])
    expect(row.ok).toBe(true)
  })

  test('방향 불일치와 원인 결함 코드는 배지 이름으로 바꾼다', () => {
    const row = fromReport(report({
      detected_defects: ['원인불명_추상표현', '동어반복_단순재진술'],
      reconciliation: { target_gap: 100, explained_sum: -100, unexplained_gap: 200, coverage_rate: null, status: 'SIGN_MISMATCH' },
    }), '원문')
    expect(row.badges).toEqual(['방향 불일치', '원인 구체화 필요', '원인 보완 필요'])
    expect(row.coverage).toBeNull()
  })

  test('금액 항목 이름은 원문 구절에서 금액 표기를 빼고 12자로 줄인다', () => {
    expect(shortLabel('2라인 컨베이어 감속기 긴급 교체(1.1억원)')).toBe('2라인 컨베이어 감속기…')
    expect(shortLabel('법무 자문 수수료 5천만원')).toBe('법무 자문 수수료')
  })

  test('백만원 표시는 천 단위 콤마와 소수 한 자리까지 쓴다', () => {
    expect(millions(-1240)).toBe('−1,240')
    expect(millions(0.06, false)).toBe('0.1')
    expect(millions(480)).toBe('+480')
    expect(millions(30, false)).toBe('30')
  })
})
