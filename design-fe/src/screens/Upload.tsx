import { useEffect, useId, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Ledger } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Guide, Page, TermTooltip, useAction, useToast } from '../components/ui'
import { CYCLE_STATUS, WORKFLOW, WORKFLOW_SCOPE } from '../domain/codes'
import { formatMonthLong } from '../domain/format'

const MONTHS = Array.from({ length: 12 }, (_, index) => index + 1)
const ACCEPT = '.xlsx'
// 서버 spring.servlet.multipart.max-file-size와 같은 20MB다.
const MAX_FILE_BYTES = 20 * 1024 * 1024
const FILE_BLOCK_NOTICE = '값을 읽을 수 없거나 코드가 맞지 않는 칸이 있으면 파일이 올라가지 않고, 어느 시트·칸인지 알려 줍니다.'
const DEFAULT_BOUNDARY_MONTH = 3
const APPROVED_NOTICE = '이번 회차 승인이 완료된 원장입니다. 수정하려면 먼저 승인본에서 승인을 철회하세요.'

type BlockDetail = { sheet: string | null; cell: string | null; message: string }

/** 422 UPLOAD_BLOCKED 응답의 error.details에서 시트·셀·사유를 꺼낸다(FR-M1-10·FN-UP-05). */
function parseBlockDetails(details: readonly unknown[]): BlockDetail[] {
  return details.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const record = item as Record<string, unknown>
    const message = typeof record.message === 'string' ? record.message.trim() : ''
    if (!message) return []
    const sheet = typeof record.sheet === 'string' && record.sheet.trim() !== '' ? record.sheet : null
    const cell = typeof record.cell === 'string' && record.cell.trim() !== '' ? record.cell : null
    return [{ sheet, cell, message }]
  })
}

function FileDrop({ file, invalid, disabled, onFile }: {
  file: File | null
  invalid: boolean
  disabled: boolean
  onFile: (file: File) => void
}) {
  const [isOver, setIsOver] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (file == null && inputRef.current) inputRef.current.value = ''
  }, [file])
  function dragOver(event: DragEvent) {
    if (disabled || !event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
    setIsOver(true)
  }
  function drop(event: DragEvent) {
    event.preventDefault()
    setIsOver(false)
    if (disabled) return
    const next = event.dataTransfer.files[0]
    if (next) onFile(next)
  }
  const activeOver = !disabled && isOver
  return (
    <div className="field">
      <label
        className="dropzone"
        data-disabled={disabled || undefined}
        data-over={activeOver || undefined}
        data-selected={!disabled && !!file && !invalid || undefined}
        onDragOver={dragOver}
        onDragLeave={() => setIsOver(false)}
        onDrop={drop}
      >
        <input
          ref={inputRef}
          className="sr-only"
          type="file"
          accept={ACCEPT}
          disabled={disabled}
          aria-label="회신 파일"
          onChange={(event) => {
            if (disabled) return
            const next = event.target.files?.[0]
            if (next) onFile(next)
          }}
        />
        <span className="dropzone-mark" aria-hidden="true"><Icon name={!disabled && file && !activeOver ? (invalid ? 'close' : 'check') : 'upload'} size={20} /></span>
        <span className="dropzone-message" role="status" aria-label="파일 선택">
          <b>{disabled ? '먼저 원장을 선택하세요' : activeOver ? '놓아서 파일 선택' : file?.name ?? '회신 엑셀을 끌어 놓거나 눌러서 고르세요'}</b>
          <span className="muted">{disabled ? '원장을 고르면 .xlsx 파일을 선택할 수 있습니다' : file && !activeOver ? '눌러서 파일 바꾸기' : `${ACCEPT} · 최대 20MB`}</span>
        </span>
      </label>
    </div>
  )
}

/** 1,024 단위로 B·KB·MB를 붙인다. */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/** 고른 파일 한 줄: 이름·크기·지우기(드라이브식). 지우면 아래 추가 설정도 함께 비운다. */
function FileRow({ file, onClear }: { file: File; onClear: () => void }) {
  return (
    <div className="upload-file-row" role="group" aria-label="고른 파일">
      <Icon name="ledgers" size={18} />
      <b className="upload-file-name">{file.name}</b>
      <span className="muted">{formatBytes(file.size)}</span>
      <button type="button" className="btn quiet" aria-label="파일 지우기" onClick={onClear}><Icon name="close" size={14} />지우기</button>
    </div>
  )
}

/** 올리는 동안 서버가 하는 일의 순서. 단계별 진행률은 꾸며 내지 않는다. */
const SERVER_STEPS: Array<{ title: string; reviewOnly?: boolean }> = [
  { title: '형식 확인' },
  { title: '숫자 읽기' },
  { title: '계획·승인본과 비교', reviewOnly: true },
]

/** 올리는 동안. 서버는 단계별 진행을 알려 주지 않으므로 순서만 적고 어디까지 왔는지는 꾸며 내지 않는다. */
function UploadProgress({ monthly, filename }: { monthly: boolean; filename: string }) {
  const steps = SERVER_STEPS.filter((step) => monthly || !step.reviewOnly).map((step) => step.title)
  return (
    <Guide label="업로드 진행">
      <p><b>파일을 전송하고 처리 결과를 기다리는 중입니다.</b> 완료되면 인식 결과가 열립니다.</p>
      <p className="upload-filename">{filename}</p>
      <ol className="server-steps">{steps.map((step) => <li key={step}>{step}</li>)}</ol>
      <span className="indeterminate" aria-hidden="true" />
      <p className="muted">{FILE_BLOCK_NOTICE}</p>
    </Guide>
  )
}

type Boundary = 'header' | 'manual'

function boundaryRangeText(month: number): string {
  return month < 12 ? `1~${month}월 실적 · ${month + 1}~12월 추정` : '1~12월 전체 실적'
}

/** 실적·추정 경계 월(첨부1만). 기본은 자동 판독(답안지 머리글), 필요하면 직접 지정한다(FR-M1-07). */
function BoundaryField({ boundary, onBoundary, month, onMonth, disabled, expectedMonth }: {
  expectedMonth?: string
  boundary: Boundary
  onBoundary: (next: Boundary) => void
  month: number
  onMonth: (next: number) => void
  disabled: boolean
}) {
  return (
    <fieldset className="field upload-fieldset" disabled={disabled}>
      <legend className="label">실적·추정 경계 월</legend>
      <div className="choice">
        <label><input type="radio" name="boundary" disabled={disabled} checked={boundary === 'header'} onChange={() => onBoundary('header')} />자동 판독 (답안지 머리글)</label>
        <label><input type="radio" name="boundary" disabled={disabled} checked={boundary === 'manual'} onChange={() => onBoundary('manual')} />직접 지정</label>
        {boundary === 'manual' && (
          <select aria-label="실적 마감 월" disabled={disabled} value={month} onChange={(event) => onMonth(Number(event.target.value))}>
            {MONTHS.map((m) => <option key={m} value={m}>{m}월까지 실적</option>)}
          </select>
        )}
        {boundary === 'manual' && !disabled && <span className="tag boundary-preview">{boundaryRangeText(month)}</span>}
      </div>
      <span className="hint">
        {disabled
          ? '유효한 .xlsx 파일을 선택하면 설정할 수 있습니다. 확정 실적의 마지막 월과 그 다음 월부터의 추정을 가르는 기준입니다.'
          : boundary === 'header'
            ? '확정 실적의 마지막 월과 다음 월부터의 추정을 가르는 기준입니다. 자동 판독은 엑셀 답안지 머리글을 읽어 그대로 적용하며 별도 월을 지정하지 않습니다.'
            : expectedMonth ? '답안지 머리글과 직접 지정한 월이 모두 제출 회차와 일치해야 합니다. 직접 지정으로 파일 경계월을 덮어쓸 수 없습니다.' : '지정한 월까지를 확정 실적, 다음 월부터 연말까지를 추정으로 구분합니다.'}
        {expectedMonth && <span> 파일 경계월과 직접 지정한 월은 제출 회차 {expectedMonth}과 일치해야 하며, 다르거나 판독할 수 없으면 업로드가 차단됩니다.</span>}
      </span>
    </fieldset>
  )
}

const TARGET_UNAVAILABLE = '선택한 제출 대상을 확인할 수 없습니다. 제출 현황에서 대상을 다시 확인하세요.'

/** 월별 회신이면 올릴 회차와 제출 대상을 찾는다. 대상이 하나로 정해져야 올릴 수 있다. */
function useUploadTarget(ledger: Ledger | undefined, preset: Ledger | undefined, monthly: boolean) {
  const { cycles } = useSession()
  const [params] = useSearchParams()
  const currentCycle = useCurrentCycle(ledger?.ledger_planning_year)
  const requestedTarget = ledger && ledger.ledger_id === preset?.ledger_id ? params.get('target') : null
  const cycle = requestedTarget
    ? cycles.find((item) => item.collection_cycle_id === params.get('cycle') && item.collection_cycle_planning_year === ledger?.ledger_planning_year)
    : currentCycle
  const cycleId = monthly ? cycle?.collection_cycle_id : undefined
  const submissions = useAsync(() => (cycleId ? api.submissions(cycleId) : Promise.resolve([])), [cycleId])
  const targets = submissions.data?.filter(({ target }) => target.ledger_id === ledger?.ledger_id && target.collection_cycle_id === cycleId && (!requestedTarget || target.cycle_target_id === requestedTarget)) ?? []
  const target = targets.length === 1 ? targets[0].target : undefined
  const approved = targets.length === 1 && targets[0].versions.some((v) => v.document_version_workflow_status === WORKFLOW.APPROVED)
  return { requestedTarget, cycle, submissions, targets, target, approved }
}

type UploadTarget = ReturnType<typeof useUploadTarget>

/** 고른 원장이 어느 회차에 어떻게 제출되는지(또는 못 올리는 이유)를 알린다. */
function TargetNotice({ monthly, hasReviewFlow, upload }: { monthly: boolean; hasReviewFlow: boolean; upload: UploadTarget }) {
  const { requestedTarget, cycle, submissions, targets, target, approved } = upload
  if (!monthly) return requestedTarget ? <Banner tone="info">{TARGET_UNAVAILABLE}</Banner> : hasReviewFlow ? <p className="hint muted">연초 계획 기준선을 만들기 위한 파일입니다. 회차 없이 올립니다.</p> : null
  if (!cycle) return <Banner tone="info">{requestedTarget ? TARGET_UNAVAILABLE : '이 원장의 계획 연도에 조회할 수 있는 회차가 없어 월별 회신을 올릴 수 없습니다. 경영기획 담당자에게 회차와 제출 대상 등록을 확인하세요.'}</Banner>
  return (
    <Async state={submissions}>
      {() => target
        ? <>{approved && <Banner tone="info">{APPROVED_NOTICE}</Banner>}<p className="hint muted">{formatMonthLong(cycle.collection_cycle_collection_month)} 회차에 제출합니다.</p></>
        : <Banner tone="info">{requestedTarget || targets.length > 1 ? TARGET_UNAVAILABLE : `이 원장은 ${formatMonthLong(cycle.collection_cycle_collection_month)} 회차의 제출 대상에 등록되어 있지 않습니다. 경영기획 담당자에게 확인하세요.`}</Banner>}
    </Async>
  )
}

interface UploadFormInput {
  file: File
  ledgerId: string
  templateId: string
  comment: string
  actualThroughMonth: number | null
  cycleTargetId: string | null
}

function buildUploadForm(input: UploadFormInput): FormData {
  const form = new FormData()
  form.set('file', input.file)
  form.set('ledger_id', input.ledgerId)
  form.set('template_id', input.templateId)
  form.set('document_version_upload_comment', input.comment)
  if (input.actualThroughMonth != null) form.set('document_version_actual_through_month', String(input.actualThroughMonth))
  if (input.cycleTargetId) form.set('cycle_target_id', input.cycleTargetId)
  return form
}

/** 서버의 "확정된 양식 설정 없음" 오류는 해야 할 일을 알려 주는 문장으로 바꾼다. */
function uploadFile(form: FormData) {
  return api.upload(form).catch((error: unknown) => {
    if (error instanceof ApiError && error.code === 'DECISION_REQUIRED') {
      throw new Error('확정된 양식 설정이 없습니다. 경영기획 담당자에게 이 양식의 확정을 요청하세요.')
    }
    throw error
  })
}

/** 업로드할 수 있는 양식. 첨부2·3(인식만 하는 양식)은 지금 쓰지 않아 검토 흐름이 있는 첨부1만 고른다(12/3). */
function useUploadTemplates() {
  return useSession().templates.filter((t) => t.template_workflow_scope === WORKFLOW_SCOPE.FULL)
}

interface TemplateFieldProps { templateId: string; hasReviewFlow: boolean; onChange: (templateId: string) => void }

function TemplateField({ templateId, hasReviewFlow, onChange }: TemplateFieldProps) {
  const templates = useUploadTemplates()
  // 양식이 하나(첨부1)면 따로 고를 줄을 두지 않고 제출 대상 설명에 이름만 적는다.
  if (templates.length <= 1) return null
  return (
    <fieldset className="field upload-fieldset">
      <legend className="label">양식</legend>
      <div className="choice">
        {templates.map((t) => (
          <label key={t.template_id}><input type="radio" name="template" checked={t.template_id === templateId} onChange={() => onChange(t.template_id)} />{t.template_name}</label>
        ))}
      </div>
      {!hasReviewFlow && <span className="hint">이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</span>}
    </fieldset>
  )
}

/** 검토 대기 중인 버전이 있으면 새로 올릴 때 대체됨이 된다고 미리 알린다. */
function PendingNotice({ ledgerId }: { ledgerId: string }) {
  const lineage = useAsync(() => (ledgerId ? api.lineage(ledgerId) : Promise.resolve(null)), [ledgerId])
  const pending = lineage.data?.versions.find((v) => v.document_version_workflow_status === WORKFLOW.PENDING)
  if (!pending) return null
  return <Banner tone="info"><span>이 원장에 검토 대기 중인 <b>v{pending.document_version_version_no}</b>(소명 전 포함)이 있습니다. 올리면 v{pending.document_version_version_no}은 <b>대체됨</b>이 되어 검토 큐에서 빠지고 버전으로만 남습니다.</span></Banner>
}

/** 폼에 입력한 값과, 그 값에서 정해지는 양식·원장·월별 여부. 고를 원장이 하나면 바로 선택한다. */
function useUploadDraft(ledgers: Ledger[], requested: Ledger | undefined) {
  const templates = useUploadTemplates()
  // 주소로 첨부2·3 원장이 넘어와도 그 양식은 고르지 않는다.
  const preset = requested && templates.some((t) => t.template_id === requested.template_id) ? requested : undefined
  const [templateId, setTemplateId] = useState(preset?.template_id ?? templates[0]?.template_id ?? '')
  const [rawLedgerId, setLedgerId] = useState(preset?.ledger_id ?? '')
  const [file, setFile] = useState<File | null>(null)
  const [boundary, setBoundary] = useState<Boundary>('header')
  const [month, setMonth] = useState(DEFAULT_BOUNDARY_MONTH)
  const [comment, setComment] = useState('')
  const hasReviewFlow = templates.find((t) => t.template_id === templateId)?.template_workflow_scope === WORKFLOW_SCOPE.FULL
  const choices = ledgers.filter((l) => l.template_id === templateId)
  const ledgerId = choices.some((l) => l.ledger_id === rawLedgerId) ? rawLedgerId : (choices.length === 1 ? choices[0].ledger_id : '')
  const ledger = choices.find((l) => l.ledger_id === ledgerId)
  // 연초 계획 기준선이 승인되기 전에는 최초 제출과 정정본 모두 회차 없이 올린다.
  const monthly = hasReviewFlow && ledger?.plan_review_event_id != null
  const resetDownstream = () => {
    setFile(null)
    setBoundary('header')
    setMonth(DEFAULT_BOUNDARY_MONTH)
    setComment('')
  }
  return {
    templateId, setTemplateId, ledgerId, setLedgerId, file, setFile,
    boundary, setBoundary, month, setMonth, comment, setComment, resetDownstream,
    hasReviewFlow, choices, ledger, monthly,
  }
}

type UploadDraft = ReturnType<typeof useUploadDraft>

function fileErrorOf(file: File | null): string | null {
  if (file == null) return null
  if (!file.name.toLowerCase().endsWith(ACCEPT)) return '.xlsx 파일만 올릴 수 있습니다.'
  return file.size > MAX_FILE_BYTES ? '20MB 이하만 올릴 수 있습니다.' : null
}

function disabledReasonOf(ledger: Ledger | undefined, file: File | null, fileError: string | null, monthly: boolean, uploadTarget: UploadTarget): string | null {
  if (!ledger && !file) return '원장과 .xlsx 파일을 선택하세요.'
  if (!ledger) return '원장을 선택하세요.'
  if (!file) return '.xlsx 파일을 선택하세요.'
  if (fileError) return '올릴 수 있는 .xlsx 파일로 바꾸세요.'
  if (monthly && uploadTarget.submissions.loading) return '제출 대상을 확인하는 중입니다.'
  if (monthly && !uploadTarget.target) return '제출 대상을 확인한 뒤 올릴 수 있습니다.'
  if (!monthly && uploadTarget.requestedTarget) return '선택한 제출 대상을 다시 확인하세요.'
  return null
}

interface UploadFieldsProps {
  draft: UploadDraft
  uploadTarget: UploadTarget
  fileError: string | null
  canSubmit: boolean
  disabledReason: string | null
  blockDetails: readonly BlockDetail[]
  onLedgerChange: (ledgerId: string) => void
  onFile: (file: File) => void
  onClearFile: () => void
  templateName: string
  action: ReturnType<typeof useAction>
}

/** 양식 다음의 입력 칸들. 고를 원장이 없으면 나머지 입력은 접는다. 양식→원장→파일 선행 단계가 채워질 때마다 다음 입력이 열린다. */
function UploadFields({ draft, uploadTarget, fileError, canSubmit, disabledReason, blockDetails, onLedgerChange, onFile, onClearFile, templateName, action }: UploadFieldsProps) {
  const { templateId, choices, ledger, ledgerId, file, boundary, setBoundary, month, setMonth, comment, setComment, hasReviewFlow, monthly } = draft
  const ledgerFieldId = useId()
  const commentFieldId = useId()
  const targetHeadId = useId()
  const fileHeadId = useId()
  if (choices.length === 0) return <p className="muted">이 양식으로 고를 수 있는 원장이 없습니다.</p>
  const ledgerReady = !!templateId && !!ledger
  const fileReady = ledgerReady && !!file && fileError == null
  const extraState = [boundary === 'manual' ? `경계 월 ${month}월까지 실적` : '경계 월 자동 판독', comment.trim() ? '코멘트 있음' : '코멘트 없음'].join(' · ')
  return <>
    <section className="upload-section" aria-labelledby={targetHeadId}>
      <div className="upload-section-head"><h2 id={targetHeadId}>제출 대상</h2>{templateName && <span className="muted">{templateName}</span>}</div>
      <div className="field">
        <div className="field-head"><label htmlFor={ledgerFieldId}>원장</label><TermTooltip term="원장" /></div>
        <select id={ledgerFieldId} disabled={!templateId} required value={ledgerId} onChange={(event) => onLedgerChange(event.target.value)}>
          <option value="">원장을 고르세요</option>
          {choices.map((l) => <option key={l.ledger_id} value={l.ledger_id}>{l.ledger_name}</option>)}
        </select>
      </div>
      {ledger && <TargetNotice monthly={monthly} hasReviewFlow={hasReviewFlow} upload={uploadTarget} />}
      <PendingNotice ledgerId={ledgerId} />
    </section>

    <section className="upload-section" aria-labelledby={fileHeadId}>
      <div className="upload-section-head"><h2 id={fileHeadId}>올릴 파일</h2></div>
      <FileDrop file={file} invalid={fileError != null} disabled={!ledgerReady} onFile={onFile} />
      {file && ledgerReady && <FileRow file={file} onClear={onClearFile} />}
      {fileError && <Banner>{fileError}</Banner>}
      <details className="upload-extra">
        <summary><span>추가 설정</span> <span className="muted">(선택)</span><span className="upload-extra-state muted">{fileReady ? extraState : '파일을 고른 뒤 설정할 수 있습니다'}</span></summary>
        <div className="upload-extra-body">
    {hasReviewFlow && <BoundaryField boundary={boundary} onBoundary={setBoundary} month={month} onMonth={setMonth} disabled={!fileReady} expectedMonth={monthly ? uploadTarget.cycle?.collection_cycle_collection_month.slice(0, 7) : undefined} />}

    <div className="field">
      <div className="field-head"><label htmlFor={commentFieldId}>업로드 코멘트</label></div>
      <textarea
        id={commentFieldId}
        aria-describedby={`${commentFieldId}-hint`}
        disabled={!fileReady}
        value={comment}
        onChange={(event) => setComment(event.target.value)}
        placeholder={fileReady ? '예: 4월 추정 수정 반영' : '유효한 .xlsx 파일을 선택한 뒤 입력할 수 있습니다'}
      />
      <span className="hint" id={`${commentFieldId}-hint`}>이 버전을 만든 이유입니다. 계보에 그대로 보입니다.</span>
    </div>
        </div>
      </details>
    </section>

    {action.error && (
      <Banner>
        <div className="upload-block-error">
          <p><b>업로드되지 않았습니다.</b> {action.error}</p>
          {blockDetails.length > 0 && (
            <ul className="upload-block-list">
              {blockDetails.map((detail, index) => {
                const location = [detail.sheet, detail.cell].filter(Boolean).join(' · ')
                return (
                  <li key={`${location}-${detail.message}-${index}`}>
                    {location && <span className="mono">{location}</span>}
                    <span>{detail.message}</span>
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      </Banner>
    )}
    <div className="upload-actions">
      {!action.busy && disabledReason && <span className="hint muted">{disabledReason}</span>}
      <button type="submit" className="btn primary" disabled={action.busy || !canSubmit}><Icon name="upload" size={15} />업로드</button>
    </div>
  </>
}

/** 우측 안내: 올리기 전 확인할 것 세 줄. */
function UploadGuidePanel() {
  return (
    <aside className="panel upload-guide" aria-label="올리기 전 확인">
      <h2>올리기 전 확인</h2>
      <ul className="upload-precautions">
        <li><span><b>.xlsx · 최대 20MB</b>만 받습니다. 읽을 수 없는 칸이 있으면 시트·칸 위치를 알려 주고 막습니다.</span></li>
        <li><span>금액은 웹에서 고치지 않습니다. <b>원본 엑셀</b>을 고쳐 새 버전으로 올립니다.</span></li>
        <li><span>검토 대기 버전이 있으면 새 파일을 올리는 순간 이전 버전은 <b>대체됨</b>이 됩니다.</span></li>
      </ul>
    </aside>
  )
}

function UploadForm({ ledgers }: { ledgers: Ledger[] }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const preset = ledgers.find((l) => l.ledger_id === params.get('ledger'))
  const draft = useUploadDraft(ledgers, preset)
  const uploadTemplates = useUploadTemplates()
  const { templateId, ledgerId, file, boundary, month, comment, hasReviewFlow, ledger, monthly } = draft
  const action = useAction()
  const [blockDetails, setBlockDetails] = useState<BlockDetail[]>([])
  const notify = useToast()
  const uploadTarget = useUploadTarget(ledger, preset, monthly)
  const { requestedTarget, submissions, target, cycle, approved } = uploadTarget
  const expectedMonth = cycle ? Number(cycle.collection_cycle_collection_month.slice(5, 7)) : DEFAULT_BOUNDARY_MONTH
  useEffect(() => { draft.setMonth(expectedMonth) }, [expectedMonth, ledgerId, draft.setMonth])
  const boundaryMismatch = monthly && boundary === 'manual' && month !== expectedMonth
  const blocked = monthly && (approved || cycle?.collection_cycle_status !== CYCLE_STATUS.OPEN || boundaryMismatch)
  const fileError = fileErrorOf(file)
  const canSubmit = !blocked && !!file && !fileError && !!ledger && (monthly ? !!target && !submissions.loading && !submissions.error : !requestedTarget)
  const disabledReason = approved && monthly ? null : boundaryMismatch ? '실적 마감 월을 제출 회차와 맞춰 주세요.' : canSubmit ? null : disabledReasonOf(ledger, file, fileError, monthly, uploadTarget)

  const clearError = () => {
    action.clear()
    setBlockDetails([])
  }
  const changeTemplate = (next: string) => {
    if (next === templateId) return
    draft.setTemplateId(next)
    draft.setLedgerId('')
    draft.resetDownstream()
    clearError()
  }
  const changeLedger = (next: string) => {
    if (next === ledgerId) return
    draft.setLedgerId(next)
    draft.resetDownstream()
    clearError()
  }
  const selectFile = (next: File) => {
    draft.setFile(next)
    clearError()
  }
  const clearFile = () => {
    draft.resetDownstream()
    clearError()
  }
  const templateName = uploadTemplates.find((t) => t.template_id === templateId)?.template_name ?? ''
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!canSubmit || !file || action.busy) return
    setBlockDetails([])
    void action.run(async () => {
      const form = buildUploadForm({ file, ledgerId, templateId, comment, actualThroughMonth: hasReviewFlow && boundary === 'manual' ? month : null, cycleTargetId: monthly && target ? target.cycle_target_id : null })
      try {
        const result = await uploadFile(form)
        notify(`v${result.version.document_version_version_no}로 올렸습니다. ${result.parse_run.parse_run_candidate_cell_count}칸 가운데 ${result.parse_run.parse_run_recognized_cell_count}칸을 읽었습니다.`)
        navigate(`/versions/${result.version.document_version_id}/recognition`)
      } catch (error) {
        if (error instanceof ApiError && error.details.length > 0) setBlockDetails(parseBlockDetails(error.details))
        throw error
      }
    })
  }

  return (
    <div className="upload-layout">
      {/* 올리는 동안에는 입력 폼 자리에 진행 안내를 둔다. 실패하면 입력한 내용 그대로 폼이 돌아온다. */}
      {action.busy && <div><UploadProgress monthly={monthly} filename={file?.name ?? ''} /></div>}
      <form className="panel" onSubmit={submit} noValidate hidden={action.busy}>
        <TemplateField templateId={templateId} hasReviewFlow={hasReviewFlow} onChange={changeTemplate} />
        <UploadFields draft={draft} uploadTarget={uploadTarget} fileError={fileError} canSubmit={canSubmit} disabledReason={disabledReason} blockDetails={blockDetails} onLedgerChange={changeLedger} onFile={selectFile} onClearFile={clearFile} templateName={templateName} action={action} />
      </form>
      <UploadGuidePanel />
    </div>
  )
}

/** 파일 업로드(UI-03). 올리면 인식 결과로 넘어간다. */
export function Upload() {
  const { identity, isPlanning } = useSession()
  const templates = useUploadTemplates()
  const hasOrganization = isPlanning || identity.memberships.some((membership) => membership.organization_member_active)
  return (
    <Page title="파일 업로드">
      {!hasOrganization
        ? <Empty title="담당 조직이 배정되지 않았습니다"><p>경영기획 담당자에게 조직 배정을 요청하세요.</p></Empty>
        : templates.length === 0
          ? <Empty title="등록된 양식이 없습니다"><p>경영기획 담당자에게 업로드에 사용할 양식의 등록과 확정을 요청하세요.</p></Empty>
          : <UploadWorkspace />}
    </Page>
  )
}

function UploadWorkspace() {
  const state = useAsync(() => api.ledgers(), [])
  return (
    <Async state={state}>
      {(ledgers) => (ledgers.length === 0
        ? <Empty title="올릴 수 있는 원장이 없습니다"><p>경영기획 담당자에게 사용할 조직·양식·연도의 원장 등록을 확인하세요.</p></Empty>
        : <UploadForm ledgers={ledgers} />)}
    </Async>
  )
}
