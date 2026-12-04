import { useEffect, useState } from 'react'
import { ApiError, type Client } from '../api/client'
import { api } from '../api/endpoints'
import type { AgentProposal, ReasonView } from '../api/types'
import { clock, latestOriginalRevision } from '../domain/thread'
import type { ThreadData } from './threadData'

const TOAST_VISIBLE_MS = 4000

/** 처리 중 표시 · 안내/완료 메시지 · 열려 있는 시트 상태. 한 번에 한 작업을 돌리고 끝나면 다시 불러온다 */
export function useActionRunner(reload: () => Promise<void>) {
  const [editing, setEditing] = useState<AgentProposal | null>(null)
  const [discarding, setDiscarding] = useState<AgentProposal | null>(null)
  const [writingReason, setWritingReason] = useState(false)
  const [rejectingDirect, setRejectingDirect] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [toast, setToast] = useState<string | null>(null)

  useEffect(() => {
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(null), TOAST_VISIBLE_MS)
    return () => window.clearTimeout(timer)
  }, [toast])

  async function runAction(work: () => Promise<void>, successToast?: string) {
    setBusy(true)
    setNotice(null)
    try {
      await work()
      if (successToast) setToast(successToast)
    } catch (e) {
      setNotice(e instanceof ApiError && e.status === 409
        ? '다른 담당자가 먼저 처리했어요. 최신 상태를 불러오세요.'
        : e instanceof Error ? e.message : '처리하지 못했어요.')
    } finally {
      setEditing(null)
      setDiscarding(null)
      setWritingReason(false)
      setRejectingDirect(false)
      setBusy(false)
      await reload()
    }
  }

  return {
    editing, setEditing, discarding, setDiscarding, writingReason, setWritingReason,
    rejectingDirect, setRejectingDirect, busy, notice, setNotice, toast, setToast, runAction,
  }
}

export type ActionRunner = ReturnType<typeof useActionRunner>

export interface ActionContext {
  client: Client
  id: string
  data: ThreadData | null
  runner: ActionRunner
}

export interface SaveReasonOptions {
  content: string
  gapCellIds: string[]
  reviseReasonId: string | null
  submitAfter: boolean
}

const latestRevisionIds = (reasons: readonly ReasonView[]): string[] =>
  reasons
    .map((r) => latestOriginalRevision(r.revisions)?.reason_revision_id)
    .filter((x): x is string => Boolean(x))

/** 제안 확인·고쳐서 확인·버리기. 결과가 FAILED면 안내, 검토 결정 확정이면 완료 메시지 */
async function actProposal({ runner }: ActionContext, work: () => Promise<AgentProposal>) {
  await runner.runAction(async () => {
    const out = await work()
    if (out.agent_proposal_status === 'FAILED') {
      runner.setNotice('CellSure가 실행하지 못했어요. 카드의 이유를 확인하세요.')
      return
    }
    if (out.agent_proposal_status === 'CONFIRMED' && out.agent_proposal_kind === 'REVIEW_DECISION') {
      runner.setToast(`${out.agent_proposal_payload.decision === 'REJECT' ? '반려' : '승인'} 확정 완료 · ${clock(out.agent_proposal_decided_at ?? new Date().toISOString())}`)
    }
  })
}

async function saveReason({ client, id, data, runner }: ActionContext, opts: SaveReasonOptions) {
  await runner.runAction(async () => {
    const saved = opts.reviseReasonId
      ? await api.reviseReason(client, opts.reviseReasonId, opts.content, opts.gapCellIds)
      : await api.saveReason(client, id, opts.content, opts.gapCellIds)
    if (opts.submitAfter && data?.versionRowVersion != null) {
      const revIds = latestRevisionIds((data.reasons ?? []).filter((r) => r.reason.gap_reason_id !== saved.reason.gap_reason_id))
      const latestSavedRev = latestOriginalRevision(saved.revisions)?.reason_revision_id
      if (latestSavedRev) revIds.push(latestSavedRev)
      await api.requestReview(client, id, revIds, data.versionRowVersion)
    }
  }, opts.submitAfter ? '소명 저장 및 검토 요청을 보냈어요.' : '소명을 저장했어요.')
}

async function submitReview({ client, id, data, runner }: ActionContext) {
  if (!data || data.versionRowVersion == null) return
  const revIds = latestRevisionIds(data.reasons)
  await runner.runAction(async () => {
    await api.requestReview(client, id, revIds, data.versionRowVersion!)
  }, '경영기획에 검토를 요청했어요.')
}

async function requestAgentDraft({ client, id, data, runner }: ActionContext) {
  await runner.runAction(async () => {
    await api.createAgentRun(client, {
      agent_run_kind: data?.workflowStatus === 'REJECTED' ? 'REVISE_REASON' : 'DRAFT_REASON',
      document_version_id: id,
      message: '미소명 갭을 확인해 소명 초안을 작성해 주세요.',
    })
  }, '부서 Agent에게 소명 초안을 요청했어요.')
}

async function approveDirect({ client, id, data, runner }: ActionContext) {
  if (!data || data.versionRowVersion == null || !data.parseRunId) return
  await runner.runAction(async () => {
    await api.approve(client, id, data.parseRunId!, data.versionRowVersion!)
  }, `승인 완료 · ${clock(new Date().toISOString())}`)
}

async function rejectDirect({ client, id, data, runner }: ActionContext, comment: string) {
  if (!data || data.versionRowVersion == null || !data.parseRunId) return
  await runner.runAction(async () => {
    await api.reject(client, id, data.parseRunId!, comment, data.versionRowVersion!)
  }, `반려 확정 · ${clock(new Date().toISOString())}`)
}

/** 화면이 부르는 동작 모음. 호출할 때마다 최신 ctx를 쓰도록 렌더마다 새로 만든다 */
export function createThreadHandlers(ctx: ActionContext) {
  return {
    confirmProposal: (p: AgentProposal, finalContent?: string) => actProposal(ctx, () => api.confirm(ctx.client, p, finalContent)),
    discardProposal: (p: AgentProposal) => actProposal(ctx, () => api.discard(ctx.client, p)),
    saveReason: (opts: SaveReasonOptions) => saveReason(ctx, opts),
    submitReview: () => submitReview(ctx),
    requestAgentDraft: () => requestAgentDraft(ctx),
    approveDirect: () => approveDirect(ctx),
    rejectDirect: (comment: string) => rejectDirect(ctx, comment),
  }
}
