import type { Row } from '../domain/submissions'
import { ChartCard } from '../components/cards'
import { COMPARING_FILTER, COMPARISON_UNAVAILABLE, QUEUE_FILTER, REASON_FILTER, statusView } from './Submissions'

/** 막대 눈금. 0(제출 전)에서 4(승인)까지 네 칸을 센다. */
export const PROGRESS_STEPS = ['제출', '갭 비교', '소명', '검토', '승인'] as const
const LAST_STEP = PROGRESS_STEPS.length - 1

const STAGE: Record<string, number> = {
  미제출: 0,
  [COMPARING_FILTER]: 1,
  [COMPARISON_UNAVAILABLE]: 1,
  [REASON_FILTER]: 2,
  반려: 2,
  [QUEUE_FILTER]: 3,
  승인: 4,
}

/** 제출 현황의 상태 키를 업무 단계(0~4)로 바꾼다. 모르는 상태(대체됨 등)는 제출만 한 것으로 본다. */
export function progressStage(key: string): number {
  return STAGE[key] ?? 1
}

/** 막대 색: 승인은 녹색, 반려는 주황, 제출 전은 회색, 나머지는 진행 중. 글자로도 상태를 함께 적는다. */
function toneOf(stage: number, tone: string): string {
  if (tone === 'approved') return 'approved'
  if (tone === 'rejected') return 'rejected'
  return stage === 0 ? 'muted' : 'pending'
}

const LEGEND = [{ label: '승인', tone: 'approved' }, { label: '진행 중', tone: 'pending' }, { label: '반려', tone: 'rejected' }, { label: '제출 전', tone: 'muted' }]

/** 업무 홈의 조직별 진행: 조직마다 이번 회차 업무 단계를 가로 막대로, 끝에 상태 글자를 둔다. */
export function OrgProgress({ rows, caption }: { rows: Row[]; caption: string }) {
  return (
    <ChartCard title="조직별 진행" caption={caption} legend={LEGEND}>
      <div className="org-progress">
        <ol className="org-progress-scale" aria-hidden="true">
          {PROGRESS_STEPS.map((step) => <li key={step}>{step}</li>)}
        </ol>
        <ul className="org-progress-list">
          {rows.map((row) => {
            const view = statusView(row)
            const stage = progressStage(view.key)
            return (
              <li key={row.submission.ledger.ledger_id} data-stage={stage} data-tone={toneOf(stage, view.tone)}>
                <span className="org-progress-name">{row.organization}</span>
                <span className="org-progress-track" aria-hidden="true"><i style={{ width: `${(stage / LAST_STEP) * 100}%` }} /></span>
                <span className="org-progress-label">{view.label}</span>
              </li>
            )
          })}
        </ul>
      </div>
    </ChartCard>
  )
}
