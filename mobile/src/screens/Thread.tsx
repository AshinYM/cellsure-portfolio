import { useEffect, useRef, type RefObject } from 'react'
import { Link, useNavigate } from 'react-router'
import type { AgentProposal } from '../api/types'
import { useLoad } from '../app/hooks'
import { openExternal } from '../app/native'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import type { ProgressStep } from '../domain/thread'
import { EditSheet, ReasonSheet, RejectSheet } from './ThreadSheets'
import { ThreadContent } from './ThreadTimeline'
import { ThumbBar } from './ThumbBar'
import { createThreadHandlers, useActionRunner, type ActionRunner } from './threadActions'
import { loadThreadData, type ThreadData } from './threadData'
import { deriveThreadView, type ThreadView } from './threadView'

const THREAD_POLL_INTERVAL_MS = 15_000

type ThreadHandlers = ReturnType<typeof createThreadHandlers>

/** 처음 확인할 제안 카드가 바뀌면 그 카드로 스크롤 */
function useScrollToPending(ref: RefObject<HTMLDivElement | null>, firstPendingId: string | null) {
  useEffect(() => {
    if (firstPendingId && ref.current && typeof ref.current.scrollIntoView === 'function') {
      ref.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
    }
  }, [firstPendingId])
}

function ThreadHeader({ kind, wide, title, onOpenWeb }: { kind: 'version' | 'cycle'; wide: boolean; title: string; onOpenWeb: () => void }) {
  return (
    <header className="topbar">
      {!wide && (
        <Link to="/threads" className="icon-btn" aria-label="대화방 목록으로"><Icon name="back" /></Link>
      )}
      <div className="title">
        <b>{title}</b>
        <span>{kind === 'cycle' ? '경영기획 Agent · 부서 Agent · 나' : '부서 Agent · 경영기획 Agent · 나'}</span>
      </div>
      <button type="button" className="icon-btn" aria-label="웹에서 열기" onClick={onOpenWeb}>
        <Icon name="external" size={20} />
      </button>
    </header>
  )
}

function ProgressSteps({ progress }: { progress: ProgressStep }) {
  return (
    <div className="mini-steps" aria-label="진행 단계">
      <span><b>{progress.label}</b> ({progress.steps.length}단계 중)</span>
      <div className="dots" aria-hidden="true">
        {progress.steps.map((s, idx) => (
          <i key={s} className={(progress.completed ? idx + 1 <= progress.step : idx + 1 < progress.step) ? 'done' : idx + 1 === progress.step ? 'now' : undefined} />
        ))}
      </div>
    </div>
  )
}

/** 처리 결과는 누른 버튼(하단 바) 바로 위에 띄운다. 본문 맨 위에 두면 아래로 내린 상태에서 실패 안내가 안 보였다(QA A-8, 12/4) */
function ActionFeedback({ toast, notice, onReload }: { toast: string | null; notice: string | null; onReload: () => void }) {
  if (!toast && !notice) return null
  return (
    <div className="action-feedback">
      {toast && <div className="toast" role="status"><Icon name="check" size={16} />{toast}</div>}
      {notice && (
        <div className="notice notice-row" role="alert">
          <span>{notice}</span>
          <button type="button" className="btn" style={{ minHeight: 34, padding: '0 10px' }} onClick={onReload}>새로 고침</button>
        </div>
      )}
    </div>
  )
}

function DiscardDialog({ busy, onCancel, onDiscard }: { busy: boolean; onCancel: () => void; onDiscard: () => void }) {
  return (
    <div className="scrim center" role="presentation">
      <div className="dialog" role="alertdialog" aria-modal="true" aria-labelledby="discard-title">
        <h2 id="discard-title" style={{ fontSize: 'var(--fs-4)' }}>이 제안을 버릴까요?</h2>
        <p className="muted">버리면 되돌릴 수 없어요. Agent가 다시 제안하기 전까지 이 건은 진행되지 않아요.</p>
        <div className="btn-row">
          <button type="button" className="btn" onClick={onCancel}>취소</button>
          <button type="button" className="btn danger" disabled={busy} onClick={onDiscard}>버리기</button>
        </div>
      </div>
    </div>
  )
}

function ThreadOverlays({ runner, handlers, view, data }: {
  runner: ActionRunner
  handlers: ThreadHandlers
  view: ThreadView
  data: ThreadData | null
}) {
  const { editing, discarding, writingReason, rejectingDirect, busy } = runner
  return (
    <>
      {editing && (
        <EditSheet proposal={editing} busy={busy} onClose={() => runner.setEditing(null)}
          onSubmit={(text) => void handlers.confirmProposal(editing, text)} />
      )}
      {writingReason && (
        <ReasonSheet
          exceededGaps={view.exceededGaps}
          linkedIds={view.linkedIds}
          existingReason={view.unexplainedGaps.length === 0 ? (data?.reasons[0] ?? null) : null}
          busy={busy}
          onClose={() => runner.setWritingReason(false)}
          onSave={(opts) => void handlers.saveReason(opts)}
        />
      )}
      {rejectingDirect && (
        <RejectSheet busy={busy} onClose={() => runner.setRejectingDirect(false)} onReject={(c) => void handlers.rejectDirect(c)} />
      )}
      {discarding && (
        <DiscardDialog busy={busy} onCancel={() => runner.setDiscarding(null)} onDiscard={() => void handlers.discardProposal(discarding)} />
      )}
    </>
  )
}

/** M-03 대화방 · Ping/반려 확인 · 소명 작성 · 경영기획 승인/반려 */
export function Thread({ kind, id, wide = false }: { kind: 'version' | 'cycle'; id: string; wide?: boolean }) {
  const session = useSession()
  const navigate = useNavigate()
  const detail = useLoad(() => loadThreadData(session.client, kind, id), [session.client, kind, id], THREAD_POLL_INTERVAL_MS)
  const runner = useActionRunner(detail.reload)
  const pendingRef = useRef<HTMLDivElement | null>(null)
  const me = session.me?.user.app_user_id ?? null
  const data = detail.data
  const view = deriveThreadView(kind, data)
  const handlers = createThreadHandlers({ client: session.client, id, data, runner })
  useScrollToPending(pendingRef, view.firstPendingId)
  const webPath = kind === 'version' ? `/versions/${id}/gaps` : '/aggregates'
  const openWeb = () => void openExternal(session.webBase.replace(/\/+$/, '') + webPath)

  return (
    <div className="screen">
      <ThreadHeader kind={kind} wide={wide} title={data ? data.title : '대화방'} onOpenWeb={openWeb} />
      {data && <ProgressSteps progress={view.progress} />}
      <ThreadContent
        kind={kind} data={data} loading={detail.loading} error={detail.error} items={view.items}
        firstPendingId={view.firstPendingId} pendingRef={pendingRef} me={me} deltaSummary={view.deltaSummary}
        exceededGaps={view.exceededGaps} linkedIds={view.linkedIds} onBackToList={() => navigate('/threads')}
      />
      <ActionFeedback toast={runner.toast} notice={runner.notice} onReload={() => void detail.reload()} />
      <ThumbBar
        kind={kind}
        activeProposal={view.activeProposal}
        workflowStatus={data?.workflowStatus ?? null}
        isPlanner={session.me?.user.app_user_role === 'PLANNER'}
        isSelfUpload={Boolean(data?.uploaderId && me && data.uploaderId === me)}
        exceededCount={view.exceededGaps.length}
        unexplainedCount={view.unexplainedGaps.length}
        hasSubmitEvent={view.hasSubmitEvent}
        canActDirect={Boolean(data?.parseRunId && data?.versionRowVersion != null)}
        busy={runner.busy}
        onConfirmProposal={(p: AgentProposal) => void handlers.confirmProposal(p)}
        onEditProposal={runner.setEditing}
        onDiscardProposal={runner.setDiscarding}
        onOpenReason={() => runner.setWritingReason(true)}
        onRequestAgentDraft={() => void handlers.requestAgentDraft()}
        onSubmitReview={() => void handlers.submitReview()}
        onApproveDirect={() => void handlers.approveDirect()}
        onOpenReject={() => runner.setRejectingDirect(true)}
        onOpenWeb={openWeb}
      />
      <ThreadOverlays runner={runner} handlers={handlers} view={view} data={data} />
    </div>
  )
}
