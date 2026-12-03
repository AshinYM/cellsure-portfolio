import { Fragment } from 'react'
import { Link } from 'react-router'
import { isRunDone, type AgentRun } from '../../api/agent'
import { Icon } from '../../components/Icon'
import { useCurrentCycle } from '../../app/session'
import { bodySegments, sourceDocId, splitFootnotes, withoutSourceId, type SourceNote } from '../../domain/footnotes'
import { formatDateTime } from '../../domain/format'
import { RichText } from './RichText'
import { RUN_POLL_MS, useRunPolling } from './RunCard'
import { useSourceFiles } from './sourceFile'

const EMPTY_REPLY = '답변이 비어 있습니다.'
const FAILED_REPLY = 'Agent가 질문에 답하지 못했습니다. 잠시 뒤 다시 질문해 주세요.'

export interface SelectedEvidence {
  runId: string
  askedAt: string
  /** 질문한 회차. 회차 없이 물으면 null이고, 그때는 AX처럼 현재 회차로 출처 파일을 찾는다 */
  cycleId: string | null
  /** 같은 답의 출처 전체. 근거 패널 위쪽에서 출처를 바꿔 볼 때 쓴다 */
  sources: SourceNote[]
  source: SourceNote
}

function sourceBadge(text: string): { label: string; tone: 'approved' | 'pending' | 'muted' } {
  if (/검토\s*대기|미승인|반려|\b(?:PENDING|REJECTED|UNAPPROVED)\b/i.test(text)) return { label: '검토·제출본 기준', tone: 'pending' }
  if (/승인본|승인됨|\bAPPROVED\b/i.test(text)) return { label: '승인본 기준', tone: 'approved' }
  return { label: '조회 출처', tone: 'muted' }
}

function extractVersionId(text: string): string | null {
  const match = /(?:버전\s*ID|\bdocument_version_id\b)\s*[:=]?\s*(\d+)\b/i.exec(text)
  return match ? match[1] : null
}

function destinationOf(text: string, isPlanning: boolean) {
  const versionId = extractVersionId(text)
  if (versionId) return { to: `/versions/${encodeURIComponent(versionId)}/gaps`, label: '해당 버전 작업공간에서 확인' }
  return isPlanning ? { to: '/gap-analysis', label: '갭 분석에서 확인하기' } : { to: '/baseline', label: '기준 버전에서 확인하기' }
}

function EvidenceBody({ evidence, isPlanning, onPick, compact }: { evidence: SelectedEvidence; isPlanning: boolean; onPick: (source: SourceNote) => void; compact?: boolean }) {
  const { source, sources } = evidence
  const current = useCurrentCycle()
  const docId = sourceDocId(source.text)
  const [fileName] = useSourceFiles(evidence.cycleId ?? current?.collection_cycle_id ?? null, docId ? [docId] : [])
  const shown = withoutSourceId(source.text)
  const badge = sourceBadge(shown)
  const parts = shown.split(/\s+[·|]\s+/).filter(Boolean)
  const destination = destinationOf(shown, isPlanning)
  const title = source.label.startsWith('DATA') ? '원장 조회' : source.label.startsWith('REF') ? '소명 근거' : '조회 출처'
  return (
    <div className="agent-side-body">
      {sources.length > 1 && (
        <div className="seg agent-evidence-tabs" role="group" aria-label="출처 선택">
          {sources.map((item) => <button key={item.label} type="button" aria-pressed={item.label === source.label} onClick={() => onPick(item)}>{item.label}</button>)}
        </div>
      )}
      <div className="agent-evidence-doc">
        <span className="agent-avatar"><Icon name="ledgers" size={20} /></span>
        <h3>{compact ? title : `출처 [${source.label}]`}</h3>
        {fileName && <p className="agent-evidence-file">{fileName}</p>}
        <p>질문 시각 <time dateTime={evidence.askedAt}>{formatDateTime(evidence.askedAt)}</time></p>
      </div>
      <span className="status" data-tone={badge.tone}>{badge.label}</span>
      <p className="agent-evidence-quote">{shown}</p>
      {!compact && parts.length > 1 && (
        <dl className="agent-evidence-parts">
          <dt>세부 항목</dt>
          {parts.map((part, index) => <dd key={index}>{part}</dd>)}
        </dl>
      )}
      <Link className="btn agent-evidence-link" to={destination.to}>{destination.label}<Icon name="chevron-right" size={14} /></Link>
      {!compact && <p className="muted agent-ev-note">답변의 숫자는 DB 조회 결과만 사용하며, 원문 수치는 연결 화면에서 직접 확인할 수 있습니다.</p>}
    </div>
  )
}

/**
 * 출처 근거 패널. Agent 화면에서는 늘 열려 있고(onClose 없음), 인사이트 분석 대화에서는 출처를 누를 때만 열고 닫는다.
 */
export function EvidencePanel({ evidence, isPlanning, onPick, onClose, compact }: {
  evidence: SelectedEvidence | null
  isPlanning: boolean
  onPick: (source: SourceNote) => void
  onClose?: () => void
  compact?: boolean
}) {
  return (
    <aside className="agent-side" aria-label="출처 근거 미리보기">
      <header>
        <h2>조회 근거</h2>
        {onClose && <button type="button" className="btn quiet agent-icon-button" aria-label="근거 닫기" onClick={onClose}><Icon name="close" size={18} /></button>}
      </header>
      {evidence ? <EvidenceBody evidence={evidence} isPlanning={isPlanning} onPick={onPick} compact={compact} /> : (
        <div className="agent-side-body agent-side-empty">
          <span className="agent-avatar"><Icon name="ledgers" size={20} /></span>
          <p>답의 출처를 누르면 조회한 원장과 소명 근거가 여기에 열립니다.</p>
        </div>
      )}
    </aside>
  )
}

function ReplyBody({ run, selectedKey, onSelectSource, compact }: { run: AgentRun; selectedKey: string | null; onSelectSource: (source: SourceNote, sources: SourceNote[]) => void; compact?: boolean }) {
  const { body, sources, more } = splitFootnotes(run.agent_run_reply_text || EMPTY_REPLY)
  const current = useCurrentCycle()
  const docIds = compact ? [] : sources.map((source) => sourceDocId(source.text)).filter((id): id is string => id !== null)
  const files = useSourceFiles(run.collection_cycle_id ?? current?.collection_cycle_id ?? null, docIds)
  const byLabel = new Map(sources.map((s) => [s.label, s]))
  const pick = (source: SourceNote) => onSelectSource(source, sources)
  const active = (label: string) => selectedKey === `${run.agent_run_id}:${label}`
  return (
    <>
      <RichText className="agent-chat-text" text={body} renderText={(text) => bodySegments(text, sources).map((segment, index) => {
        if (!('cite' in segment)) return <Fragment key={index}>{segment.text}</Fragment>
        const source = byLabel.get(segment.cite)
        return source ? (
          <button key={index} type="button" className="agent-cite-btn" aria-pressed={active(segment.cite)} aria-label={`출처 ${segment.cite} 근거 보기`} onClick={() => pick(source)}>
            [{segment.cite}]
          </button>
        ) : <sup key={index} className="agent-cite">{segment.cite}</sup>
      })} />
      {compact && sources.length > 0 && (
        <div className="insights-chat-sources">
          <button type="button" className="btn quiet" aria-expanded={sources.some(({ label }) => active(label))} onClick={() => pick(sources[0])}>
            <Icon name="ledgers" size={16} />조회 근거 {sources.length}건
          </button>
          {more && <span>원장 출처 {more}</span>}
        </div>
      )}
      {!compact && sources.length > 0 && (
        <section className="agent-sources" aria-label="출처">
          {files.length > 0 && <p className="agent-source-files"><span>출처 파일</span>{files.map((file) => <b key={file}>{file}</b>)}</p>}
          <ul>
            {sources.map((source) => (
              <li key={source.label}>
                <button type="button" className="agent-source-chip" aria-pressed={active(source.label)} title={withoutSourceId(source.text)} onClick={() => pick(source)}>
                  <span className="agent-cite-label">{source.label}</span>
                  <span className="agent-source-text">{withoutSourceId(source.text)}</span>
                </button>
              </li>
            ))}
          </ul>
          {more && <p className="muted agent-source-more">원장 출처 {more}</p>}
        </section>
      )}
    </>
  )
}

function Reply({ run, pollError, selectedKey, onSelectSource, compact }: {
  run: AgentRun
  pollError: string | null
  selectedKey: string | null
  onSelectSource: (source: SourceNote, sources: SourceNote[]) => void
  compact?: boolean
}) {
  if (!isRunDone(run.agent_run_status)) {
    return (
      <>
        <p className="muted" role="status">답을 만드는 중입니다.{!compact && ` ${RUN_POLL_MS / 1000}초마다 확인합니다.`}</p>
        {pollError && <p className="form-error" role="alert">상태를 읽지 못했습니다. 다시 시도합니다. {pollError}</p>}
      </>
    )
  }
  if (run.agent_run_status === 'FAILED') return <p className="form-error" role="alert">{run.agent_run_error_message || FAILED_REPLY}</p>
  return <ReplyBody run={run} selectedKey={selectedKey} onSelectSource={onSelectSource} compact={compact} />
}

/** 질문과 답 한 쌍. 끝나지 않은 질문은 이어서 상태를 읽는다. */
export function ChatTurn({ initial, selectedKey, onSelectSource, compact }: {
  initial: AgentRun
  selectedKey: string | null
  onSelectSource: (run: AgentRun, source: SourceNote, sources: SourceNote[]) => void
  compact?: boolean
}) {
  const { run, pollError } = useRunPolling(initial)
  return (
    <article className="agent-turn-pair" aria-label="질문과 답">
      <div className="agent-turn user">
        <span className="agent-avatar" aria-hidden="true">나</span>
        <div className="agent-turn-main">
          <p className="agent-user-message">{run.agent_run_message}</p>
          <time className="muted" dateTime={run.agent_run_created_at}>{formatDateTime(run.agent_run_created_at)}</time>
        </div>
      </div>
      <div className="agent-turn">
        <span className="agent-avatar" aria-hidden="true"><Icon name="sparkles" size={17} /></span>
        <div className="agent-turn-main">
          <span className="agent-author">CellSure Agent</span>
          <Reply run={run} pollError={pollError} selectedKey={selectedKey} onSelectSource={(source, sources) => onSelectSource(run, source, sources)} compact={compact} />
        </div>
      </div>
    </article>
  )
}
