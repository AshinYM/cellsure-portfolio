import { useId, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Ledger } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Guide, Page, TermTooltip, useAction, useToast } from '../components/ui'
import { WORKFLOW, WORKFLOW_SCOPE } from '../domain/codes'
import { formatMonthLong } from '../domain/format'

const MONTHS = Array.from({ length: 12 }, (_, index) => index + 1)
const ACCEPT = '.xlsx'
// 서버 spring.servlet.multipart.max-file-size와 같은 20MB다.
const MAX_FILE_BYTES = 20 * 1024 * 1024
const FILE_BLOCK_NOTICE = '값을 읽을 수 없거나 코드가 맞지 않는 칸이 있으면 파일이 올라가지 않고, 어느 시트·칸인지 알려 줍니다.'

const LEGEND_STYLE = { padding: 0, marginBottom: 4, fontSize: 12, fontWeight: 600 }
const FIELDSET_STYLE = { border: 0, padding: 0, margin: '0 0 14px' }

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

function FileDrop({ file, invalid, onFile }: { file: File | null; invalid: boolean; onFile: (file: File) => void }) {
  const [isOver, setIsOver] = useState(false)
  function dragOver(event: DragEvent) {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.dataTransfer.dropEffect = 'copy'
    setIsOver(true)
  }
  function drop(event: DragEvent) {
    event.preventDefault()
    setIsOver(false)
    const next = event.dataTransfer.files[0]
    if (next) onFile(next)
  }
  return (
    <div className="field">
      <span className="label">파일 <span className="field-badge required" aria-hidden="true">필수</span></span>
      <label className="dropzone" data-over={isOver || undefined} data-selected={!!file && !invalid || undefined} onDragOver={dragOver} onDragLeave={() => setIsOver(false)} onDrop={drop}>
        <input className="sr-only" type="file" accept={ACCEPT} aria-label="회신 파일" onChange={(event) => {
          const next = event.target.files?.[0]
          if (next) onFile(next)
        }} />
        <span className="dropzone-mark" aria-hidden="true"><Icon name={file && !isOver ? (invalid ? 'close' : 'check') : 'upload'} size={20} /></span>
        <span className="dropzone-message" role="status" aria-label="파일 선택">
          <b>{isOver ? '놓아서 파일 선택' : file?.name ?? '회신 엑셀을 끌어 놓거나 눌러서 고르세요'}</b>
          <span className="muted">{file && !isOver ? '눌러서 파일 바꾸기' : `${ACCEPT} · 최대 20MB`}</span>
        </span>
      </label>
    </div>
  )
}

/** 올린 뒤 서버가 하는 일과 그때 알아 둘 것. 폼 옆의 안내와 처리 중 표시가 같은 순서를 쓴다. */
const SERVER_STEPS: Array<{ title: string; text: string; reviewOnly?: boolean }> = [
  { title: '형식 확인', text: '확장자와 양식이 맞지 않으면 올라가지 않고 이유를 알려 줍니다.' },
  { title: '숫자 읽기', text: `칸마다 조직·계정·기간과 값을 읽습니다. ${FILE_BLOCK_NOTICE}` },
  { title: '계획·승인본과 비교', text: '연초 계획, 직전 승인본과 달라진 칸(갭)을 찾습니다.', reviewOnly: true },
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

/** 실적·추정 경계 월(첨부1만). 기본은 답안지 머리글에서 읽고, 필요하면 제출 때 지정한다(FR-M1-07). */
function BoundaryField({ boundary, onBoundary, month, onMonth }: { boundary: Boundary; onBoundary: (next: Boundary) => void; month: number; onMonth: (next: number) => void }) {
  return (
    <fieldset className="field" style={FIELDSET_STYLE}>
      <legend className="label" style={LEGEND_STYLE}>실적·추정 경계 월 <span className="field-badge optional" aria-hidden="true">선택</span></legend>
      <div className="choice">
        <label><input type="radio" name="boundary" checked={boundary === 'header'} onChange={() => onBoundary('header')} />답안지 머리글에서 읽기</label>
        <label><input type="radio" name="boundary" checked={boundary === 'manual'} onChange={() => onBoundary('manual')} />직접 지정</label>
        {boundary === 'manual' && (
          <select aria-label="실적 마감 월" value={month} onChange={(event) => onMonth(Number(event.target.value))}>
            {MONTHS.map((m) => <option key={m} value={m}>{m}월까지 실적</option>)}
          </select>
        )}
      </div>
      <span className="hint">실적이 확정된 마지막 월입니다. 기본은 회신 엑셀 답안지 머리글 (예: 1~9월 실적 · 10~12월 추정)에서 자동으로 읽으며, 머리글을 읽지 못할 때만 직접 지정하세요.</span>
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
  return { requestedTarget, cycle, submissions, targets, target }
}

type UploadTarget = ReturnType<typeof useUploadTarget>

/** 고른 원장이 어느 회차에 어떻게 제출되는지(또는 못 올리는 이유)를 알린다. */
function TargetNotice({ monthly, hasReviewFlow, upload }: { monthly: boolean; hasReviewFlow: boolean; upload: UploadTarget }) {
  const { requestedTarget, cycle, submissions, targets, target } = upload
  if (!monthly) return requestedTarget ? <Banner tone="info">{TARGET_UNAVAILABLE}</Banner> : hasReviewFlow ? <p className="hint muted">연초 계획 기준선을 만들기 위한 파일입니다. 회차 없이 올립니다.</p> : null
  if (!cycle) return <Banner tone="info">{requestedTarget ? TARGET_UNAVAILABLE : '이 원장의 계획 연도에 조회할 수 있는 회차가 없어 월별 회신을 올릴 수 없습니다. 경영기획 담당자에게 회차와 제출 대상 등록을 확인하세요.'}</Banner>
  return (
    <Async state={submissions}>
      {() => target
        ? <p className="hint muted">{formatMonthLong(cycle.collection_cycle_collection_month)} 회차에 제출합니다.</p>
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

interface TemplateFieldProps { templateId: string; hasReviewFlow: boolean; onChange: (templateId: string) => void }

function TemplateField({ templateId, hasReviewFlow, onChange }: TemplateFieldProps) {
  const { templates } = useSession()
  if (templates.length === 1) {
    return (
      <div className="field">
        <span className="label">양식</span>
        <div className="template-single"><span className="tag">{templates[0].template_name}</span></div>
        {!hasReviewFlow && <span className="hint">이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</span>}
      </div>
    )
  }
  return (
    <fieldset className="field" style={FIELDSET_STYLE}>
      <legend className="label" style={LEGEND_STYLE}>양식</legend>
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
function useUploadDraft(ledgers: Ledger[], preset: Ledger | undefined) {
  const { templates } = useSession()
  const [templateId, setTemplateId] = useState(preset?.template_id ?? templates[0]?.template_id ?? '')
  const [rawLedgerId, setLedgerId] = useState(preset?.ledger_id ?? '')
  const [file, setFile] = useState<File | null>(null)
  const [boundary, setBoundary] = useState<Boundary>('header')
  const [month, setMonth] = useState(3)
  const [comment, setComment] = useState('')
  const hasReviewFlow = templates.find((t) => t.template_id === templateId)?.template_workflow_scope === WORKFLOW_SCOPE.FULL
  const choices = ledgers.filter((l) => l.template_id === templateId)
  const ledgerId = choices.some((l) => l.ledger_id === rawLedgerId) ? rawLedgerId : (choices.length === 1 ? choices[0].ledger_id : '')
  const ledger = choices.find((l) => l.ledger_id === ledgerId)
  // 연초 계획 기준선이 승인되기 전에는 최초 제출과 정정본 모두 회차 없이 올린다.
  const monthly = hasReviewFlow && ledger?.plan_review_event_id != null
  return { templateId, setTemplateId, ledgerId, setLedgerId, file, setFile, boundary, setBoundary, month, setMonth, comment, setComment, hasReviewFlow, choices, ledger, monthly }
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
  onFile: (file: File) => void
  onClearError: () => void
  action: ReturnType<typeof useAction>
}

/** 양식 다음의 입력 칸들. 고를 원장이 없으면 나머지 입력은 접는다. 채워도 올릴 수 없는 칸을 보이지 않는다. */
function UploadFields({ draft, uploadTarget, fileError, canSubmit, disabledReason, blockDetails, onFile, onClearError, action }: UploadFieldsProps) {
  const { choices, ledger, ledgerId, setLedgerId, file, boundary, setBoundary, month, setMonth, comment, setComment, hasReviewFlow, monthly } = draft
  const ledgerFieldId = useId()
  const commentFieldId = useId()
  if (choices.length === 0) return <p className="muted">이 양식으로 고를 수 있는 원장이 없습니다.</p>
  return <>
    <div className="field">
      <div className="field-head"><label htmlFor={ledgerFieldId}>원장</label><TermTooltip term="원장" /><span className="field-badge required">필수</span></div>
      <select id={ledgerFieldId} aria-describedby={`${ledgerFieldId}-hint`} required value={ledgerId} onChange={(event) => { setLedgerId(event.target.value); onClearError() }}>
        <option value="">원장을 고르세요</option>
        {choices.map((l) => <option key={l.ledger_id} value={l.ledger_id}>{l.ledger_name}</option>)}
      </select>
      <span className="hint" id={`${ledgerFieldId}-hint`}>원장은 조직 + 양식 + 경영계획 연도입니다. 새 파일은 이 원장의 다음 버전이 됩니다.</span>
    </div>

    {ledger && <TargetNotice monthly={monthly} hasReviewFlow={hasReviewFlow} upload={uploadTarget} />}

    <FileDrop file={file} invalid={fileError != null} onFile={onFile} />
    {fileError && <Banner>{fileError}</Banner>}

    {hasReviewFlow && <BoundaryField boundary={boundary} onBoundary={setBoundary} month={month} onMonth={setMonth} />}

    <div className="field">
      <div className="field-head"><label htmlFor={commentFieldId}>업로드 코멘트</label><span className="field-badge optional">선택</span></div>
      <textarea id={commentFieldId} aria-describedby={`${commentFieldId}-hint`} value={comment} onChange={(event) => setComment(event.target.value)} placeholder="예: 4월 추정 수정 반영" />
      <span className="hint" id={`${commentFieldId}-hint`}>이 버전을 만든 이유입니다. 계보에 그대로 보입니다.</span>
    </div>

    <PendingNotice ledgerId={ledgerId} />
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
    <div className="row-actions upload-submit">
      <button type="submit" className="btn primary" disabled={action.busy || !canSubmit}><Icon name="upload" size={15} />업로드</button>
      {!action.busy && disabledReason && <span className="hint muted">{disabledReason}</span>}
    </div>
  </>
}

/** 우측 38% 안내 패널: 올린 뒤 서버 처리 3단계와 재업로드 유의사항을 상시 표시한다(G1-M03, R1 §2.2-4). */
function UploadGuidePanel({ monthly, hasReviewFlow }: { monthly: boolean; hasReviewFlow: boolean }) {
  const steps = SERVER_STEPS.filter((step) => !step.reviewOnly || (hasReviewFlow && monthly) || hasReviewFlow)
  return (
    <aside className="panel upload-guide" aria-label="업로드 처리 안내">
      <h2>올리면 이렇게 처리됩니다</h2>
      <ol className="flow">
        {steps.map((step) => (
          <li key={step.title}>
            <b>{step.title}</b>
            <span>{step.text}</span>
          </li>
        ))}
      </ol>
      <div className="upload-guide-notes">
        <h3>재업로드 유의사항</h3>
        <ul>
          <li>금액을 고칠 때는 웹에서 직접 편집하지 않고 원본 엑셀을 수정해 새 버전으로 다시 올립니다.</li>
          <li><b>.xlsx</b> 형식 · 최대 <b>20MB</b> 파일만 올릴 수 있습니다.</li>
          <li>같은 원장에 새 파일을 올리면 이전 검토 대기 버전은 <b>대체됨</b>으로 바뀝니다.</li>
        </ul>
      </div>
    </aside>
  )
}

function UploadForm({ ledgers }: { ledgers: Ledger[] }) {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const preset = ledgers.find((l) => l.ledger_id === params.get('ledger'))
  const draft = useUploadDraft(ledgers, preset)
  const { templateId, ledgerId, file, boundary, month, comment, hasReviewFlow, ledger, monthly } = draft
  const action = useAction()
  const [blockDetails, setBlockDetails] = useState<BlockDetail[]>([])
  const notify = useToast()
  const uploadTarget = useUploadTarget(ledger, preset, monthly)
  const { requestedTarget, submissions, target } = uploadTarget
  const fileError = fileErrorOf(file)
  const canSubmit = !!file && !fileError && !!ledger && (monthly ? !!target && !submissions.loading && !submissions.error : !requestedTarget)
  const disabledReason = canSubmit ? null : disabledReasonOf(ledger, file, fileError, monthly, uploadTarget)

  const clearError = () => {
    action.clear()
    setBlockDetails([])
  }
  const changeTemplate = (next: string) => {
    draft.setTemplateId(next)
    draft.setLedgerId('')
    clearError()
  }
  const selectFile = (next: File) => {
    draft.setFile(next)
    clearError()
  }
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
        <UploadFields draft={draft} uploadTarget={uploadTarget} fileError={fileError} canSubmit={canSubmit} disabledReason={disabledReason} blockDetails={blockDetails} onFile={selectFile} onClearError={clearError} action={action} />
      </form>
      <UploadGuidePanel monthly={monthly} hasReviewFlow={hasReviewFlow} />
    </div>
  )
}

/** 파일 업로드(UI-03). 올리면 인식 결과로 넘어간다. */
export function Upload() {
  const { identity, isPlanning, templates } = useSession()
  const hasOrganization = isPlanning || identity.memberships.some((membership) => membership.organization_member_active)
  return (
    <Page title="파일 업로드" purpose="회신 파일을 올리면 원장에 새 버전이 생깁니다. 금액을 수정하려면 엑셀을 고쳐 다시 올리세요.">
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
