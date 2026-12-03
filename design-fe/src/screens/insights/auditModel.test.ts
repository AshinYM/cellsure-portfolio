import { describe, expect, test } from 'vitest'
import type { ExplanationAuditReport } from '../../api/explanationAudits'
import { auditDifference, demoRows, fromReport, thousands } from './auditModel'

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
      '조직E · 광고선전비', '조직B · 수선유지비', '조직D · 지급수수료',
      '조직C · 외주가공비', '조직E · 판매촉진비', '조직A · 제품매출',
    ])
    expect(demoRows[0].badges).toEqual(['금액 미기재', '반영 예정월 없음'])
    expect(demoRows.filter(({ ok }) => ok)).toHaveLength(1)
  })

  test('합성 예시의 소명 초과는 확인 비율 150%와 금액 초과 질문을 만든다', () => {
    const fee = demoRows.find(({ account }) => account === '지급수수료')
    expect(fee?.coverage).toBe(150)
    expect(fee?.badges).toEqual(['소명 금액 초과'])
    expect(auditDifference(fee!)).toEqual({ label: '초과 소명 금액', value: '30,000' })
    expect(fee?.questions[0]).toContain('[금액 초과] 소명 합계(△90,000 천원)가 실제 갭(△60,000 천원)을 30,000 천원 초과합니다.')
  })

  test('비용 계정 응답은 천원을 유지하고 부호를 손익 영향 기준으로 뒤집는다', () => {
    const row = fromReport(report(), '원문')
    expect([row.gap, row.explained, row.unexplained]).toEqual([-260000, -160000, -100000])
    expect(row.coverage).toBeCloseTo(61.54)
    expect(row.excerpts).toEqual(['감속기 긴급 교체(1.1억원)', '보수 자재비(5천만원)'])
    expect(row.badges).toEqual(['금액 일부 미소명', '반영 예정월 없음'])
    expect(row.questions).toEqual(['[금액 미소명] 실제 갭 2.6억원 중 1.6억원만 소명되었습니다.'])
    expect(row.ok).toBe(false)
  })

  test('매출 계정은 부호를 그대로 두고, 일치하고 결함이 없으면 정상 일치다', () => {
    const row = fromReport(report({
      sheet_type: 'REVENUE', detected_defects: [], followup_questions: [],
      reconciliation: { target_gap: 480000, explained_sum: 480000, unexplained_gap: 0, coverage_rate: '1', status: 'MATCHED' },
    }), '원문')
    expect([row.gap, row.unexplained, row.coverage]).toEqual([480000, 0, 100])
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

  test('비용 계정 범위를 손익 영향 기준으로 정렬하고 부호 충돌을 미기재와 구분한다', () => {
    const range = fromReport(report({ detected_defects: [], followup_questions: [], reconciliation: {
      target_gap: 260000, explained_sum: 260000, unexplained_gap: 0, coverage_rate: '1', status: 'MATCHED',
      is_range_match: true, explained_min_krw_thousand: 240000, explained_max_krw_thousand: 280000,
    } }), '원문')
    expect(range.range).toEqual([-280000, -240000])
    expect(range.ok).toBe(true)
    const conflict = fromReport(report({ detected_defects: [], reconciliation: {
      target_gap: 260000, explained_sum: 0, unexplained_gap: 260000, coverage_rate: null,
      status: 'NO_AMOUNT_MENTIONED', sign_direction_conflict: true,
    } }), '원문')
    expect(conflict.badges).toEqual(['방향 불일치'])
  })

  test('천원 표시는 콤마와 원 단위 정밀도를 유지한다', () => {
    expect(thousands(-1240)).toBe('△1,240')
    expect(thousands(-0.065, false)).toBe('△0.065')
    expect(thousands(480)).toBe('+480')
    expect(thousands(30, false)).toBe('30')
  })
})
