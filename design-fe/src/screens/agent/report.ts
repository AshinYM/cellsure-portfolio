import type { AgentRun } from '../../api/agent'

/** 리포트 초안은 전용 API가 없어 질문(ASK) 실행으로 만든다. 요청문 첫 줄의 머리표로 리포트 요청을 가려낸다. */
export type ReportKind = 'MONTHLY' | 'ANNUAL'

export const REPORT_HEADER = '[CellSure 리포트 초안]'
export const REPORT_DRAFT_MARK = 'AI 초안 · 사람이 검토 후 확정'
export const REPORT_NOTE = '초안이며 숫자는 DB 조회 결과입니다. 최종 판단은 사람이 합니다.'

export const REPORT_KIND_LABEL: Record<ReportKind, string> = {
  MONTHLY: '월간 실적 요약',
  ANNUAL: '연간 갭 분석·내년 계획 제안',
}

const REPORT_KINDS = Object.keys(REPORT_KIND_LABEL) as ReportKind[]
const HEADER_SEPARATOR = ' | '

const REPORT_INSTRUCTION: Record<ReportKind, string> = {
  MONTHLY: '이 회차의 월간 실적을 요약한 리포트 초안을 써 줘. 구성: 한 줄 요약, 계정별 실적(계획 대비 차이), 갭과 소명 현황, 확인이 필요한 항목.',
  ANNUAL: '이 해의 연간 갭 분석과 내년 계획 제안 초안을 써 줘. 구성: 우선 검토할 조직·계정, 최근 12개월 계획과 실적 차이, 반복 원인과 소명 근거, 차년도 계획 반영 제안. 금액은 숫자와 분리해 표 위에 단위(천원)를 표시한다.',
}

const REPORT_PRINCIPLES = [
  '숫자는 DB 조회 결과만 쓰고, 조회하지 않은 숫자를 만들거나 고치지 않는다.',
  '숫자마다 출처 각주(조회한 회차·계정·버전)를 단다.',
  '사람이 검토하기 전의 초안이다. 확정된 결론처럼 쓰지 않는다.',
]

/** 요청문 틀. 첫 줄은 머리표·종류·대상이고, 아래 원칙이 숫자·각주·초안 규칙을 못 박는다. */
export function buildReportMessage(kind: ReportKind, target: string): string {
  return [
    `${REPORT_HEADER} ${REPORT_KIND_LABEL[kind]}${HEADER_SEPARATOR}${target}`,
    `대상: ${target}`,
    REPORT_INSTRUCTION[kind],
    '작성 원칙:',
    ...REPORT_PRINCIPLES.map((line) => `- ${line}`),
  ].join('\n')
}

export interface ReportMeta {
  kind: ReportKind
  kindLabel: string
  target: string
  title: string
}

/** 리포트 요청으로 만든 질문 실행이면 종류·대상을 되돌려 주고, 아니면 null. */
export function reportMeta(run: AgentRun): ReportMeta | null {
  if (run.agent_run_kind !== 'ASK') return null
  const firstLine = run.agent_run_message.split('\n', 1)[0]
  if (!firstLine.startsWith(`${REPORT_HEADER} `)) return null
  const [kindLabel, target] = firstLine.slice(REPORT_HEADER.length + 1).split(HEADER_SEPARATOR)
  const kind = kindLabel === '연간 갭 분석·내년 계획 제언'
    ? 'ANNUAL'
    : REPORT_KINDS.find((value) => REPORT_KIND_LABEL[value] === kindLabel)
  if (!kind || !target) return null
  return { kind, kindLabel: REPORT_KIND_LABEL[kind], target, title: `${REPORT_KIND_LABEL[kind]} · ${target}` }
}

export function reportFileName(meta: ReportMeta): string {
  return `CellSure_리포트_${meta.target}_${meta.kindLabel.replaceAll('·', '_').replaceAll(' ', '')}.md`
}

const KST_FULL = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

/** 리포트에 적는 생성 시각(한국 시간, 연도 포함). 끝난 시각이 없으면 요청 시각. */
export function reportCreatedAt(run: AgentRun): string {
  const at = new Date(run.agent_run_finished_at ?? run.agent_run_created_at)
  if (Number.isNaN(at.getTime())) return run.agent_run_created_at
  const part = Object.fromEntries(KST_FULL.formatToParts(at).map((p) => [p.type, p.value]))
  return `${part.year}-${part.month}-${part.day} ${part.hour}:${part.minute}`
}

/** 미리보기와 같은 내용을 Markdown으로 만든다. */
export function reportMarkdown(run: AgentRun): string {
  const meta = reportMeta(run)
  const body = (run.agent_run_reply_text ?? '').trimEnd()
  return [
    `# ${meta?.title ?? '리포트'}`,
    '',
    `- 생성 시각: ${reportCreatedAt(run)}`,
    `- 대상: ${meta?.target ?? '—'}`,
    `- ${REPORT_DRAFT_MARK}. ${REPORT_NOTE}`,
    '',
    '---',
    '',
    body,
    '',
  ].join('\n')
}
