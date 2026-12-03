import { addReviewEvent, addVersion, specsOf, type Db } from '../api/mock/db'

/** 합성 회차의 미제출 대상도 채워 마감 가능한 상태를 준비한다. */
export function approveCycleTargets(db: Db, cycleId = db.cycles[0].collection_cycle_id) {
  for (const target of db.targets.filter((t) => t.collection_cycle_id === cycleId)) {
    const version = db.versions.filter((v) => v.cycle_target_id === target.cycle_target_id).at(-1) ?? addVersion(db, {
      ...specsOf(db, db.versions[0].document_version_id), ledgerId: target.ledger_id, cycleTargetId: target.cycle_target_id,
      uploaderId: 'u-a1', comment: '', fileName: '합성.xlsx', createdAt: '2026-11-10T09:00:00+09:00',
    }).version
    if (version.document_version_workflow_status !== 'APPROVED') addReviewEvent(db, {
      versionId: version.document_version_id, action: 'APPROVE', toStatus: 'APPROVED', actorId: 'u-p1', at: '2026-11-11T09:00:00+09:00',
    })
  }
}
