// 소명 검증 대기열 한 줄. 합성 예시와 실제 응답(R')을 같은 모양으로 바꿔 화면은 하나만 그린다.
import type { ApprovalStatus, ExplanationAuditReport, ReconciliationStatus } from '../../api/explanationAudits'
import { demoAudits, type DemoAudit } from './auditData'
import { thousands } from './ui'

export { thousands }

export interface AuditRow {
  id: string
  orgId: string
  org: string
  account: string
  status: ApprovalStatus
  /** 천원, 손익 영향 기준(비용 초과 = −) */
  gap: number
  explained: number
  unexplained: number
  /** 소명 합계 ÷ 원장 갭 × 100. 갭이 0이면 null */
  coverage: number | null
  recon: ReconciliationStatus
  nature: string
  text: string
  excerpts: string[]
  range?: readonly [number, number]
  directionConflict?: boolean
  badges: string[]
  findings: string[]
  questions: string[]
  ok: boolean
}

export const STATUS_LABEL: Record<ApprovalStatus, string> = { APPROVED: '승인', UNAPPROVED: '[미승인]', REJECTED: '[반려]' }

/** 결함 코드 → 배지·확인 사항·(합성 예시용) 보완 질문. 실제 응답의 질문은 분석 서비스 문장을 그대로 쓴다. */
const DEFECTS: Record<string, { badge: string; finding: string; question: string }> = {
  MISSING_RECOVERY_MONTH: {
    badge: '반영 예정월 없음',
    finding: "'이연'으로 적은 항목이 언제 반영(해소)될지 적혀 있지 않습니다.",
    question: "[이연 시점] '이연/이월'로 기재한 항목이 어느 월/분기에 실제 반영(해소)될 예정인지 명시해 주세요.",
  },
  원인불명_추상표현: {
    badge: '원인 구체화 필요',
    finding: "'대외 여건', '기타 내부 이슈' 같은 추상 표현만 있고 구체적인 사건이 없습니다.",
    question: "[구체화 요청] '기타 내부 이슈/시장 상황' 등 추상 표현의 구체적 이벤트명과 영향 금액을 보완해 주세요.",
  },
  동어반복_단순재진술: {
    badge: '원인 보완 필요',
    finding: '금액이 늘었다는 사실만 다시 적었고 원인이 없습니다.',
    question: '[원인 보완] 단순 수치 증감 표현 외에 구체적인 운영 원인(물량·단가·프로젝트·채용 등)을 명시해 주세요.',
  },
}

function judge(row: Pick<AuditRow, 'gap' | 'explained' | 'unexplained' | 'recon' | 'directionConflict'>) {
  const { gap, explained, unexplained } = row
  if (row.directionConflict) return {
    badge: '방향 불일치',
    finding: '원문에서 증감 방향과 금액의 부호가 충돌한 항목이 있습니다.',
    question: '소명에 적힌 증감 방향과 금액의 부호를 확인해 주세요.',
  }
  switch (row.recon) {
    case 'NO_AMOUNT_MENTIONED': return {
      badge: '금액 미기재',
      finding: `원장 갭 ${thousands(gap)} 중 원인별 금액이 하나도 적혀 있지 않습니다.`,
      question: `[금액 미기재] 실제 갭 ${thousands(gap)} 천원에 대한 원인별 금액 내역이 확인되지 않았습니다. 주요 원인별 금액을 기입해 주세요.`,
    }
    case 'UNDER_EXPLAINED': return {
      badge: '금액 일부 미소명',
      finding: `미확인 금액 ${thousands(unexplained)}: 해당 품목과 금액 근거가 없습니다.`,
      question: `[금액 미소명] 실제 갭 ${thousands(gap)} 천원 중 ${thousands(explained)} 천원만 소명되어 미소명 잔액 ${thousands(unexplained)} 천원이 남아 있습니다. 잔액의 주요 원인 항목과 금액을 회신해 주세요.`,
    }
    case 'OVER_EXPLAINED': return {
      badge: '소명 금액 초과',
      finding: '소명 금액의 크기가 원장 갭을 초과했습니다.',
      question: `[금액 초과] 소명 합계(${thousands(explained)} 천원)가 실제 갭(${thousands(gap)} 천원)을 ${thousands(Math.abs(unexplained), false)} 천원 초과합니다. 중복 기재, 단위 오기 또는 상쇄(감소) 요인 누락을 확인해 주세요.`,
    }
    case 'SIGN_MISMATCH': return {
      badge: '방향 불일치',
      finding: `소명 합계 ${thousands(explained)}의 방향이 원장 갭 ${thousands(gap)}과 반대입니다.`,
      question: `[방향 불일치] 실제 갭은 ${thousands(gap)} 천원이나 소명 합계는 반대 방향(${thousands(explained)} 천원)입니다. 증감 방향과 금액 부호를 확인해 주세요.`,
    }
    default: return null
  }
}

function withJudgement(base: Omit<AuditRow, 'badges' | 'findings' | 'questions' | 'ok'>, defects: readonly string[], questions: string[] | null): AuditRow {
  const verdict = judge(base)
  const known = defects.map(code => DEFECTS[code]).filter(Boolean)
  const badges = [...(verdict ? [verdict.badge] : []), ...known.map(({ badge }) => badge)]
  if (defects.some(code => !Object.hasOwn(DEFECTS, code))) badges.push('추가 확인 필요')
  return {
    ...base,
    badges,
    findings: [...(verdict ? [verdict.finding] : []), ...known.map(({ finding }) => finding)],
    questions: questions ?? [...(verdict ? [verdict.question] : []), ...known.map(({ question }) => question)],
    ok: badges.length === 0,
  }
}

function reconOf(gap: number, explained: number, hasItems: boolean): ReconciliationStatus {
  if (!hasItems) return 'NO_AMOUNT_MENTIONED'
  if (gap * explained < 0) return 'SIGN_MISMATCH'
  if (Math.abs(explained) > Math.abs(gap)) return 'OVER_EXPLAINED'
  return Math.abs(explained) < Math.abs(gap) ? 'UNDER_EXPLAINED' : 'MATCHED'
}

function fromDemo(demo: DemoAudit): AuditRow {
  const explained = demo.items.reduce((sum, { value }) => sum + value, 0)
  const unexplained = demo.gap - explained
  return withJudgement({
    id: demo.id, orgId: demo.org, org: `조직${demo.org}`, account: demo.account, status: demo.status, nature: demo.nature, text: demo.text,
    gap: demo.gap * 1000, explained: explained * 1000, unexplained: unexplained * 1000,
    coverage: demo.gap ? explained / demo.gap * 100 + 0 : null,
    recon: reconOf(demo.gap, explained, demo.items.length > 0),
    excerpts: demo.items.map(({ raw }) => raw),
  }, demo.defects, null)
}

/** 비용 계정은 실적 − 계획을 뒤집어 손익 영향 기준으로 맞춘다. */
export function fromReport(report: ExplanationAuditReport, sourceText: string): AuditRow {
  const flip = report.sheet_type === 'OPEX' ? -1 : 1
  const toImpact = (thousand: number) => flip * thousand + 0
  const { reconciliation: recon } = report
  const explained = toImpact(recon.explained_sum)
  const excerpts = [...new Set(report.mentioned_items
    .filter(item => !item.is_duplicate_or_subtotal && (item.normalized_krw_thousand != null
      || (item.normalized_min_krw_thousand != null && item.normalized_max_krw_thousand != null)))
    .map(item => item.raw_text))]
  const { explained_min_krw_thousand: min, explained_max_krw_thousand: max } = recon
  const range = recon.is_range_match && min != null && max != null
    ? [Math.min(toImpact(min), toImpact(max)), Math.max(toImpact(min), toImpact(max))] as const
    : undefined
  return withJudgement({
    id: report.doc_id, orgId: report.org_id, org: report.org_name, account: report.account_name ?? report.account_code,
    status: report.approval_status, nature: report.audit.claimed_nature, text: sourceText,
    gap: toImpact(recon.target_gap), explained, unexplained: toImpact(recon.unexplained_gap),
    coverage: recon.coverage_rate === null ? null : Number(recon.coverage_rate) * 100,
    recon: recon.status, excerpts, range, directionConflict: recon.sign_direction_conflict,
  }, report.detected_defects, [...report.followup_questions])
}

export function auditDifference(row: AuditRow) {
  if (row.recon === 'OVER_EXPLAINED') {
    return { label: '초과 소명 금액', value: thousands(Math.abs(row.unexplained), false) }
  }
  const label = row.recon === 'SIGN_MISMATCH' ? '차이 금액' : '미확인 금액'
  return { label, value: thousands(row.unexplained) }
}

/** 확인 필요 먼저, 미확인 금액이 큰 순, 배지가 많은 순 */
export function ordered(rows: readonly AuditRow[]): AuditRow[] {
  return [...rows].sort((a, b) => Number(a.ok) - Number(b.ok)
    || Math.abs(b.unexplained) - Math.abs(a.unexplained)
    || b.badges.length - a.badges.length)
}

export const demoRows: readonly AuditRow[] = ordered(demoAudits.map(fromDemo))
