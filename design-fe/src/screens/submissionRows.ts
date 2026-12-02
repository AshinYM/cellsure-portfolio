import { api } from '../api/endpoints'
import type { useSession } from '../app/session'
import { REVIEW_STAGE, reviewStage } from '../domain/reviewStage'
import { toRow } from '../domain/submissions'

type OrganizationLookup = Pick<ReturnType<typeof useSession>, 'orgName' | 'orgMembers'>

/**
 * SY-02의 빈 갭은 비교 전과 비교 후 0건 모두 가능하다(R2a P0-3). 이 경우에만 GP-01의 비교 목록을 확인한다.
 * 회차 밖에서 승인된 현재 반영 버전 번호(ORG-09)는 SY-02 versions에 없으므로 VE-04로 한 번만 조회한다.
 */
export async function loadSubmissionRows(cycleId: string, { orgName, orgMembers }: OrganizationLookup) {
  const submissions = await api.submissions(cycleId)
  return Promise.all(submissions.map(async (submission) => {
    const { gaps, ledger, review_events: events, versions } = submission
    const organization = orgName(ledger.organization_id)
    const members = orgMembers(ledger.organization_id)
    const latest = versions.at(-1)
    const needsGapCheck = latest != null && gaps.length === 0 && reviewStage(latest, events, gaps, false) === REVIEW_STAGE.GAPS_NOT_READY
    const currentEvent = events.find((e) => e.review_event_id === ledger.current_review_event_id)
    const hasCurrentNo = versions.some((v) => v.document_version_id === currentEvent?.document_version_id)
    const needsBaselineNo = ledger.current_review_event_id != null && !hasCurrentNo

    const [gapCheck, currentNo] = await Promise.all([
      needsGapCheck
        ? api.gaps(latest.document_version_id)
          .then((comparison) => ({ gaps: comparison.gaps, ready: comparison.comparisons.length > 0 as boolean | null }))
          .catch(() => ({ gaps, ready: null as boolean | null }))
        : Promise.resolve({ gaps, ready: (gaps.length > 0) as boolean | null }),
      needsBaselineNo
        ? api.baseline(ledger.ledger_id, ledger.current_review_event_id!)
          .then((view) => view.version.document_version_version_no)
          .catch(() => undefined)
        : Promise.resolve(undefined),
    ])

    const nextSubmission = gapCheck.gaps === gaps ? submission : { ...submission, gaps: gapCheck.gaps }
    return toRow(nextSubmission, organization, members, gapCheck.ready, currentNo)
  }))
}
