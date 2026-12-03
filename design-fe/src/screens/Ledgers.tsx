import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import type { Ledger, Lineage, Version } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page, Status, TermTooltip } from '../components/ui'
import { FilterCard } from '../components/cards'
import { SourceDownloadButton } from '../components/SourceDownloadButton'
import { REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { formatDateTime } from '../domain/format'
import { GAPS_NOT_READY_TEXT, QUEUE_LABEL, REASON_PENDING_LABEL, rejectionGuide, REVIEW_STAGE, reviewStage } from '../domain/reviewStage'
import { approvalEventOf, versionLabel, versionOfEvent } from './version/useVersionData'

export function LedgerSelect({ ledgers, value, onChange }: { ledgers: Ledger[]; value: string; onChange: (ledgerId: string) => void }) {
  return (
    <label>원장
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {ledgers.map((l) => <option key={l.ledger_id} value={l.ledger_id}>{l.ledger_name}</option>)}
      </select>
    </label>
  )
}

function formatActorTime(actor: string, at: string): string {
  return actor && actor !== '—' ? `${actor} · ${formatDateTime(at)}` : formatDateTime(at)
}

/** 검토 대기·반려 버전의 제출 단계와 재제출 안내. 갭을 받기 전에는 어느 쪽으로도 표시하지 않는다. */
function useSubmissionStage(lineage: Lineage, version: Version) {
  const status = version.document_version_workflow_status
  // 검토 대기 버전은 소명 전·검토 큐를, 반려 버전은 소명 보완 재요청·새 버전 업로드를 가리려고 갭을 받는다.
  const needsGaps = status === WORKFLOW.PENDING || status === WORKFLOW.REJECTED
  const gapView = useAsync(() => (needsGaps ? api.gaps(version.document_version_id) : Promise.resolve(null)), [version.document_version_id, needsGaps])
  const stage = gapView.data ? reviewStage(version, lineage.review_events, gapView.data.gaps, gapView.data.comparisons.length > 0) : null
  const guide = gapView.data ? rejectionGuide(version, lineage.versions, gapView.data.gaps) : null
  return { gapView, stage, guide }
}

const STAGE_TEXT = {
  [REVIEW_STAGE.REASON_PENDING]: `${REASON_PENDING_LABEL}입니다. 조직 소명 작성 중입니다.`,
  [REVIEW_STAGE.IN_QUEUE]: `${QUEUE_LABEL}에 있습니다. 경영기획 승인·반려 대기 중입니다.`,
  [REVIEW_STAGE.GAPS_NOT_READY]: GAPS_NOT_READY_TEXT,
}

/** 이 버전을 계보의 다른 버전과 견주는 차이 표로 가는 선택. */
function CompareChooser({ lineage, version }: { lineage: Lineage; version: Version }) {
  const [compareWith, setCompareWith] = useState('')
  const others = lineage.versions.filter((v) => v.document_version_id !== version.document_version_id)
  if (others.length === 0) return null
  return (
    <div className="filters compare-chooser version-detail-compare">
      <label>다른 버전과 비교
        <select value={compareWith} onChange={(event) => setCompareWith(event.target.value)}>
          <option value="">버전을 고르세요</option>
          {others.map((v) => <option key={v.document_version_id} value={v.document_version_id}>v{v.document_version_version_no}</option>)}
        </select>
      </label>
      {compareWith
        ? <Link className="btn" to={`/ledgers/${lineage.ledger.ledger_id}/compare?left=${compareWith}&right=${version.document_version_id}`}>차이 표 보기</Link>
        : <button type="button" className="btn" disabled>차이 표 보기</button>}
    </div>
  )
}

function VersionDetail({ lineage, version, isCurrent, isResubmission }: {
  lineage: Lineage
  version: Version
  isCurrent: boolean
  isResubmission: boolean
}) {
  const { isPlanning, userName } = useSession()
  const file = lineage.files.find((f) => f.file_asset_id === version.file_asset_id)
  const status = version.document_version_workflow_status
  const rejection = lineage.review_events.filter((e) => e.document_version_id === version.document_version_id && e.review_event_action === REVIEW_ACTION.REJECT).at(-1)
  const approval = approvalEventOf(lineage, version.document_version_id)
  const supersededBy = lineage.versions.find((v) => v.document_version_id === version.superseded_by_document_version_id)
  const path = `/versions/${version.document_version_id}`
  const { gapView, stage, guide } = useSubmissionStage(lineage, version)
  const isMyTurn = stage === (isPlanning ? REVIEW_STAGE.IN_QUEUE : REVIEW_STAGE.REASON_PENDING)
  const isApproved = approval != null && status === WORKFLOW.APPROVED
  const hasNotice = stage != null || gapView.error != null || rejection != null || guide != null || supersededBy != null

  return (
    <section className="panel version-detail" aria-label={`v${version.document_version_version_no} 상세`}>
      <header className="version-detail-head">
        <div className="version-detail-title">
          <h2>v{version.document_version_version_no}</h2>
          <Status status={status} />
          {isCurrent && <span className="tag ok">현재 반영</span>}
          {isResubmission && <span className="tag">재제출</span>}
        </div>
        <p className={version.document_version_upload_comment ? 'version-detail-comment' : 'version-detail-comment muted'}>
          {version.document_version_upload_comment || '생성 사유 없음'}
        </p>
      </header>

      {hasNotice && (
        <dl className="kv version-detail-group version-detail-notice">
          {stage && <><dt>제출 상태</dt><dd>{STAGE_TEXT[stage]}</dd></>}
          {gapView.error != null && <><dt>제출 상태</dt><dd className="form-error" role="alert">제출 상태를 불러오지 못했습니다. {errorMessage(gapView.error)}</dd></>}
          {rejection && <><dt>반려 사유</dt><dd>{rejection.review_event_review_comment}</dd></>}
          {guide && <><dt>재제출</dt><dd>{guide}</dd></>}
          {supersededBy && <><dt>대체</dt><dd>v{supersededBy.document_version_version_no} 업로드로 검토 큐에서 빠졌습니다.</dd></>}
        </dl>
      )}

      <dl className="kv version-detail-group">
        <dt>제출</dt><dd>{formatActorTime(userName(version.app_user_id), version.document_version_created_at)}</dd>
        {isApproved && <><dt>승인</dt><dd>{formatActorTime(userName(approval.app_user_id), approval.review_event_acted_at)}{isCurrent && <span className="muted"> · 현재 반영</span>}</dd></>}
        <dt>원본 파일</dt><dd className="source-file-row"><span>{file?.file_asset_original_name}</span> <SourceDownloadButton key={version.document_version_id} versionId={version.document_version_id} fileName={file?.file_asset_original_name} className="btn" /></dd>
        <dt>비교 기준</dt><dd><b>{versionLabel(versionOfEvent(lineage, version.comparison_baseline_review_event_id))}</b> <span className="muted">· 직전 달 마감 승인본(없으면 추정 비교 생략)</span></dd>
        <dt>계획 기준선</dt><dd><b>{versionLabel(versionOfEvent(lineage, version.plan_baseline_review_event_id))}</b> <span className="muted">· 연초 승인 계획</span></dd>
      </dl>

      <div className="row-actions version-detail-actions">
        <Link className="btn" to={`${path}/recognition`}>인식 결과 열기</Link>
        {status != null && <Link className={isMyTurn ? 'btn primary' : (status === WORKFLOW.PENDING ? 'btn tonal' : 'btn')} to={`${path}/gaps`}>{isPlanning ? '갭·소명 검토하기' : '갭·소명 열기'}</Link>}
        {isApproved && <Link className="btn primary" to={`/baseline?ledger=${lineage.ledger.ledger_id}&event=${approval.review_event_id}`}>기준 버전으로 보기</Link>}
      </div>
      <CompareChooser lineage={lineage} version={version} />
    </section>
  )
}

function LineageView({ lineage }: { lineage: Lineage }) {
  const { userName } = useSession()
  const [selectedId, setSelectedId] = useState(lineage.versions.at(-1)?.document_version_id ?? '')
  const current = versionOfEvent(lineage, lineage.ledger.current_review_event_id)
  const selected = lineage.versions.find((v) => v.document_version_id === selectedId) ?? lineage.versions.at(-1)
  if (!selected) {
    return <Empty title="이 원장에 버전이 없습니다"><Link className="btn primary" to={`/upload?ledger=${lineage.ledger.ledger_id}`}>파일 업로드</Link></Empty>
  }
  const statusOf = (versionId: string | null) => lineage.versions.find((v) => v.document_version_id === versionId)?.document_version_workflow_status
  const selectedIsCurrent = selected.document_version_id === current?.document_version_id
  const selectedIsResubmission = statusOf(selected.previous_document_version_id) === WORKFLOW.REJECTED
  return (
    <>
      <p className="lede" style={{ marginBottom: 16 }}>
        {current
          ? <>현재 반영 버전은 <b>{versionLabel(current)}</b>입니다. 전사 집계와 확정 계획·마감 실적 보호의 기준입니다.</>
          : '아직 현재 반영된 승인 버전이 없습니다. 첫 승인이 완료되면 비교 기준으로 고정됩니다.'}{' '}
        <TermTooltip term="계보" />
      </p>
      <div className="lineage">
        <ol className="timeline" aria-label="버전 계보(최신순)">
          {[...lineage.versions].reverse().map((version) => {
            const isCurrent = version.document_version_id === current?.document_version_id
            const isResubmission = statusOf(version.previous_document_version_id) === WORKFLOW.REJECTED
            return (
              <li key={version.document_version_id} data-current={isCurrent || undefined} data-dim={version.document_version_workflow_status === WORKFLOW.SUPERSEDED || undefined}>
                <button type="button" aria-pressed={version.document_version_id === selected.document_version_id} onClick={() => setSelectedId(version.document_version_id)}>
                  <span className="head">
                    <b>v{version.document_version_version_no}</b>
                    <Status status={version.document_version_workflow_status} />
                    {isCurrent && <span className="tag">현재 반영</span>}
                    {isResubmission && <span className="tag">재제출</span>}
                  </span>
                  <span className={version.document_version_upload_comment ? 'comment' : 'comment muted'}>{version.document_version_upload_comment || '코멘트 없음'}</span>
                  <span className="meta">{formatActorTime(userName(version.app_user_id), version.document_version_created_at)} · 비교 기준 {versionLabel(versionOfEvent(lineage, version.comparison_baseline_review_event_id))}</span>
                </button>
              </li>
            )
          })}
        </ol>
        <VersionDetail key={selected.document_version_id} lineage={lineage} version={selected} isCurrent={selectedIsCurrent} isResubmission={selectedIsResubmission} />
      </div>
    </>
  )
}

/** 원장·버전 계보(UI-05). 승인은 버전의 "검토·승인"에서 하도록 한곳으로 모았다. */
export function Ledgers() {
  const { ledgerId } = useParams()
  const navigate = useNavigate()
  const ledgers = useAsync(() => api.ledgers(), [])
  // 처음 열 때는 승인본이 있는 원장부터 보인다(빈 원장의 빈 화면으로 시작하지 않게).
  const firstLedger = ledgers.data?.find((l) => l.current_review_event_id != null) ?? ledgers.data?.[0]
  const activeId = ledgerId ?? firstLedger?.ledger_id
  const lineage = useAsync(() => (activeId ? api.lineage(activeId) : Promise.resolve(null)), [activeId])
  return (
    <Page title="원장·버전 계보" purpose="원장별 제출 이력과 현재 반영 중인 승인 버전을 확인합니다." actions={lineage.data && <Link className="btn" to={`/upload?ledger=${lineage.data.ledger.ledger_id}`}>새 버전 올리기</Link>}>
      <Async state={ledgers}>
        {(list) => (list.length === 0 ? <Empty title="볼 수 있는 원장이 없습니다" /> : (
          <>
            <FilterCard label="원장 선택" className="filters"><LedgerSelect ledgers={list} value={activeId ?? ''} onChange={(id) => navigate(`/ledgers/${id}`)} /></FilterCard>
            <Async state={lineage}>{(data) => (data ? <LineageView key={data.ledger.ledger_id} lineage={data} /> : null)}</Async>
          </>
        ))}
      </Async>
    </Page>
  )
}
