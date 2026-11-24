import { api } from '../api/endpoints'
import type { Ledger, Version } from '../api/schema'
import { WORKFLOW } from '../domain/codes'

export type PendingBaseline = { ledger: Ledger; version: Version }

/**
 * 회차 없는 연초 기준선 검토 대기본. 회차별 제출 현황(Submission)에는 회차 대상만 나와 빠지므로 원장 계보에서 찾는다.
 * 기준선은 요청 없이 바로 검토 큐다(기획서 M3-14).
 * shortcut: 원장마다 계보를 한 번씩 부른다. 원장이 많아지면 검토 대기 버전 목록 API로 바꾼다.
 */
export async function pendingBaselines(): Promise<PendingBaseline[]> {
  const ledgers = await api.ledgers()
  const lineages = await Promise.all(ledgers.map((ledger) => api.lineage(ledger.ledger_id)))
  return lineages.flatMap(({ ledger, versions }) => {
    const latest = versions.at(-1)
    return latest && latest.cycle_target_id == null && latest.document_version_workflow_status === WORKFLOW.PENDING ? [{ ledger, version: latest }] : []
  })
}
