import { useState } from 'react'
import { isCycleClosed, RUN_KIND_LABEL, runKindsFor, runTargetOf, type AgentRun, type AgentRunKind } from '../../api/agent'
import { api } from '../../api/endpoints'
import type * as S from '../../api/schema'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Banner, Field, useAction } from '../../components/ui'
import { CYCLE_STATUS, WORKFLOW, workflowView } from '../../domain/codes'
import { formatMonthLong, ledgerLabel } from '../../domain/format'

export const MESSAGE_MAX = 2000
const CLOSED_HINT = '마감된 회차입니다. 소명 작성·검토 요청은 경영기획이 회차를 다시 열어야 할 수 있습니다. 질문(조회)은 계속 할 수 있습니다.'
const KIND_HINT: Record<AgentRunKind, string> = {
  DRAFT_REASON: '고른 버전의 갭에 대한 소명 초안을 만듭니다. 결과는 확정할 제안으로 남습니다.',
  REVISE_REASON: '이미 쓴 소명을 요청한 방향으로 고쳐 씁니다.',
  REVIEW_REASONS: '고른 버전의 소명이 기준에 맞는지 검토하고 승인·반려를 제안합니다.',
  REVIEW_AGGREGATE: '고른 회차의 집계 확정·보류를 제안합니다. 확정하면 회차가 마감됩니다.',
  ASK: '조회 질문입니다. 답의 숫자는 DB 조회 결과만 씁니다.',
}

const cycleLabel = (cycle: S.Cycle) => `${formatMonthLong(cycle.collection_cycle_collection_month)} 회차${cycle.collection_cycle_status === CYCLE_STATUS.CLOSED ? ' (마감)' : ''}`

/** 소명 초안·고쳐 쓰기는 검토 대기 버전에만 붙는다(AX VERSION_NOT_PENDING). 반려 버전을 고르면 Agent가 이유 없이 "제안 미생성"으로 끝났다(QA A-3, 12/4). */
const REASON_KINDS: readonly AgentRunKind[] = ['DRAFT_REASON', 'REVISE_REASON']
const NOT_PENDING_HINT = '검토 대기 버전에만 소명을 만들 수 있습니다. 반려됐으면 반려 사유를 반영한 파일을 다시 올린 뒤 요청하세요.'

/** 조직마다 가장 최근 버전. 소명 작성·검토는 최신 버전을 대상으로 한다. */
function latestVersions(submissions: S.Submission[], pendingOnly: boolean): Array<{ id: string; label: string; disabled: boolean }> {
  return submissions.flatMap((submission) => {
    const version = submission.versions.at(-1)
    return version ? [{ id: version.document_version_id, label: `${ledgerLabel(submission.ledger.ledger_name)} · v${version.document_version_version_no} (${workflowView(version.document_version_workflow_status).label})`,
      disabled: pendingOnly && version.document_version_workflow_status !== WORKFLOW.PENDING }] : []
  })
}

interface Props {
  parent: AgentRun | null
  onCancelParent: () => void
  onCreated: (run: AgentRun) => void
}

/** 대화형 실행 요청(API-AX-07). 이어 묻기는 이전 실행(parent_agent_run_id)의 종류·대상을 이어받는다. */
export function RunComposer({ parent, onCancelParent, onCreated }: Props) {
  const { isPlanning, cycles } = useSession()
  const currentCycle = useCurrentCycle()
  // 숫자 질문(ASK)은 대화 탭의 RAG 대화에서 한다. 업무 요청은 Agent 협업을 시작하는 종류만 고른다.
  const kinds: readonly AgentRunKind[] = runKindsFor(isPlanning).filter((value) => value !== 'ASK')
  const action = useAction()
  const [kind, setKind] = useState<AgentRunKind>(() => (parent && kinds.includes(followKind(parent)) ? followKind(parent) : kinds[0]))
  const [cycleId, setCycleId] = useState(() => parent?.collection_cycle_id ?? currentCycle?.collection_cycle_id ?? cycles.at(-1)?.collection_cycle_id ?? '')
  const [versionId, setVersionId] = useState(() => parent?.document_version_id ?? '')
  const [message, setMessage] = useState('')
  const target = runTargetOf(kind)
  const versions = useAsync(() => (target === 'version' && cycleId ? api.submissions(cycleId) : Promise.resolve([])), [target, cycleId])
  const options = latestVersions(versions.data ?? [], REASON_KINDS.includes(kind))
  const enabled = options.filter((option) => !option.disabled)
  const selectedVersion = enabled.some((option) => option.id === versionId) ? versionId : (parent ? '' : enabled[0]?.id ?? '')
  const selectedCycle = cycles.find((cycle) => cycle.collection_cycle_id === cycleId)
  const canJumpOpenCycle = Boolean(
    currentCycle
    && currentCycle.collection_cycle_status === CYCLE_STATUS.OPEN
    && currentCycle.collection_cycle_id !== cycleId
    && (selectedCycle?.collection_cycle_status === CYCLE_STATUS.CLOSED || (target === 'version' && !versions.loading && options.length === 0)),
  )
  const targetReady = target === null || (target === 'cycle' ? cycleId !== '' : selectedVersion !== '')
  const requestedVersion = target === 'version' ? selectedVersion : target === null ? parent?.document_version_id ?? undefined : undefined
  const requestedCycle = target !== null ? cycleId : parent?.collection_cycle_id ?? undefined
  const continuesParent = parent?.agent_run_status === 'SUCCEEDED'
    && (parent.document_version_id ?? undefined) === requestedVersion
    && (parent.collection_cycle_id ?? undefined) === requestedCycle
  const tooLong = message.length > MESSAGE_MAX
  const canSend = targetReady && message.trim() !== '' && !tooLong && !action.busy

  const send = () => action.run(async () => {
    try {
      const run = await api.createAgentRun({
        agent_run_kind: kind, message,
        ...(requestedVersion ? { document_version_id: requestedVersion } : {}),
        ...(requestedCycle ? { collection_cycle_id: requestedCycle } : {}),
        ...(continuesParent ? { parent_agent_run_id: parent.agent_run_id } : {}),
      })
      setMessage('')
      onCreated(run)
    } catch (error) {
      throw isCycleClosed(error) ? new Error(CLOSED_HINT) : error
    }
  })

  return (
    <form className="agent-composer" aria-label="Agent에게 요청" onSubmit={(event) => { event.preventDefault(); if (canSend) void send() }}>
      {parent && (
        <Banner tone="info"><span>{continuesParent ? '이어 묻는 중' : '새 질문으로 요청'}: {RUN_KIND_LABEL[parent.agent_run_kind]} · {parent.agent_run_message?.slice(0, 40)}</span><button type="button" className="btn" onClick={onCancelParent}>새로 묻기</button></Banner>
      )}
      <Field label="요청 종류" hint={KIND_HINT[kind]}>
        {(props) => <select {...props} value={kind} onChange={(event) => setKind(event.target.value as AgentRunKind)}>{kinds.map((value) => <option key={value} value={value}>{RUN_KIND_LABEL[value]}</option>)}</select>}
      </Field>
      {target !== null && (
        <Field label="회차">
          {(props) => <select {...props} value={cycleId} onChange={(event) => setCycleId(event.target.value)}>{cycles.map((cycle) => <option key={cycle.collection_cycle_id} value={cycle.collection_cycle_id}>{cycleLabel(cycle)}</option>)}</select>}
        </Field>
      )}
      {canJumpOpenCycle && currentCycle && (
        <div className="agent-cycle-jump">
          <span className="muted">현재 열린 회차에서 대상을 고를 수 있습니다.</span>
          <button type="button" className="btn" onClick={() => setCycleId(currentCycle.collection_cycle_id)}>
            열린 회차({formatMonthLong(currentCycle.collection_cycle_collection_month)})로 이동
          </button>
        </div>
      )}
      {target === 'version' && (
        <Field label="대상 버전" hint={versions.loading ? '불러오는 중' : options.length === 0 ? '이 회차에 고를 수 있는 버전이 없습니다.' : enabled.length < options.length && !selectedVersion ? NOT_PENDING_HINT : parent && !selectedVersion ? '이전 대상 버전이 최신 목록에 없습니다. 새 질문의 대상 버전을 골라 주세요.' : undefined}>
          {(props) => <select {...props} value={selectedVersion} onChange={(event) => setVersionId(event.target.value)} disabled={enabled.length === 0}>{!selectedVersion && <option value="">대상 버전을 골라 주세요</option>}{options.map((option) => <option key={option.id} value={option.id} disabled={option.disabled}>{option.label}{option.disabled ? ' · 소명 불가' : ''}</option>)}</select>}
        </Field>
      )}
      <Field label="요청 내용" hint={`${message.length} / ${MESSAGE_MAX}자`} error={tooLong ? `${MESSAGE_MAX}자까지 쓸 수 있습니다.` : null}>
        {(props) => <textarea {...props} rows={2} value={message} onChange={(event) => setMessage(event.target.value)} placeholder="예: 지급수수료 갭의 원인을 수수료율 변경 중심으로 정리해 주세요" />}
      </Field>
      {action.error && <p className="form-error" role="alert">{action.error}</p>}
      <div className="row-actions"><button type="submit" className="btn primary" disabled={!canSend}>{action.busy ? '보내는 중' : '요청 보내기'}</button></div>
    </form>
  )
}

/** 소명 초안 뒤에 이어 묻는 말은 보통 고쳐 달라는 요청이다. */
function followKind(parent: AgentRun): AgentRunKind {
  return parent.agent_run_kind === 'DRAFT_REASON' ? 'REVISE_REASON' : parent.agent_run_kind
}
