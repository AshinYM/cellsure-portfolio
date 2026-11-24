import { useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { ApiError } from '../api/client'
import { api } from '../api/endpoints'
import type { Ledger } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Field, Guide, Page, useAction, useToast } from '../components/ui'
import { WORKFLOW, WORKFLOW_SCOPE } from '../domain/codes'
import { formatMonthLong } from '../domain/format'

const MONTHS = Array.from({ length: 12 }, (_, index) => index + 1)
const ACCEPT = '.xlsx'
// 서버 spring.servlet.multipart.max-file-size와 같은 20MB다.
const MAX_FILE_BYTES = 20 * 1024 * 1024
const FILE_BLOCK_NOTICE = '값을 읽을 수 없거나 코드가 맞지 않는 칸이 있으면 파일이 올라가지 않고, 어느 시트·칸인지 알려 줍니다.'

const LEGEND_STYLE = { padding: 0, marginBottom: 4, fontSize: 12, fontWeight: 600 }
const FIELDSET_STYLE = { border: 0, padding: 0, margin: '0 0 14px' }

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
      <span className="label">파일</span>
      <label className="dropzone" data-over={isOver || undefined} data-selected={!!file && !invalid || undefined} onDragOver={dragOver} onDragLeave={() => setIsOver(false)} onDrop={drop}>
        <input className="sr-only" type="file" accept={ACCEPT} aria-label="회신 파일" onChange={(event) => {
          const next = event.target.files?.[0]
          if (next) onFile(next)
        }} />
        <span className="dropzone-mark" aria-hidden="true"><Icon name={file && !isOver ? (invalid ? 'close' : 'check') : 'upload'} size={20} /></span>
        <span className="dropzone-message" role="status" aria-label="파일 선택">
          <b>{isOver ? '놓아서 파일 선택' : file?.name ?? '회신 엑셀을 끌어 놓거나 눌러서 고르세요'}</b>
          <span className="muted">{file && !isOver ? '눌러서 파일 바꾸기' : ACCEPT}</span>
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

/** 폼 옆 안내: 올리면 무슨 일이 일어나는지. 폼만 덩그러니 두지 않고 다음에 벌어질 일을 미리 보인다. */
function AfterUpload({ hasReviewFlow, monthly }: { hasReviewFlow: boolean; monthly: boolean }) {
  return (
    <section className="panel after-upload" aria-label="올린 뒤에 일어나는 일">
      <h2>올린 뒤에 일어나는 일</h2>
      <ol className="flow">
        {SERVER_STEPS.filter((step) => monthly || !step.reviewOnly).map((step) => <li key={step.title}><b>{step.title}</b><span>{step.text}</span></li>)}
        <li><b>인식 결과 열림</b><span>읽힌 숫자를 원본 칸과 맞춰 보는 화면으로 넘어갑니다.{monthly ? ' 올리면 소명 전이 되고, 기준 초과 갭에 소명을 모두 붙여 검토를 요청하면 검토 큐에 들어갑니다(기준 초과 갭이 0건이면 바로 검토 큐).' : hasReviewFlow && ' 기준선은 검토 요청 없이 바로 검토 큐에 들어갑니다.'}</span></li>
      </ol>
      <p className="hint muted">숫자는 화면에서 고치지 않습니다. 틀렸으면 엑셀을 고쳐 새 버전으로 올립니다.</p>
    </section>
  )
}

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
      <legend className="label" style={LEGEND_STYLE}>실적·추정 경계 월</legend>
      <div className="choice">
        <label><input type="radio" name="boundary" checked={boundary === 'header'} onChange={() => onBoundary('header')} />답안지 머리글에서 읽기</label>
        <label><input type="radio" name="boundary" checked={boundary === 'manual'} onChange={() => onBoundary('manual')} />직접 지정</label>
        {boundary === 'manual' && (
          <select aria-label="실적 마감 월" value={month} onChange={(event) => onMonth(Number(event.target.value))}>
            {MONTHS.map((m) => <option key={m} value={m}>{m}월까지 실적</option>)}
          </select>
        )}
      </div>
    </fieldset>
  )
}

function UploadForm({ ledgers }: { ledgers: Ledger[] }) {
  const { templates, cycles } = useSession()
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const preset = ledgers.find((l) => l.ledger_id === params.get('ledger'))
  const [templateId, setTemplateId] = useState(preset?.template_id ?? templates[0]?.template_id ?? '')
  const [ledgerId, setLedgerId] = useState(preset?.ledger_id ?? '')
  const [file, setFile] = useState<File | null>(null)
  const [boundary, setBoundary] = useState<Boundary>('header')
  const [month, setMonth] = useState(3)
  const [comment, setComment] = useState('')
  const upload = useAction()
  const notify = useToast()

  const template = templates.find((t) => t.template_id === templateId)
  const hasReviewFlow = template?.template_workflow_scope === WORKFLOW_SCOPE.FULL
  const choices = ledgers.filter((l) => l.template_id === templateId)
  const ledger = choices.find((l) => l.ledger_id === ledgerId)
  // 연초 계획 기준선이 승인되기 전에는 최초 제출과 정정본 모두 회차 없이 올린다.
  const monthly = hasReviewFlow && ledger?.plan_review_event_id != null
  const currentCycle = useCurrentCycle(ledger?.ledger_planning_year)
  const requestedTarget = ledger && ledger.ledger_id === preset?.ledger_id ? params.get('target') : null
  const cycle = requestedTarget
    ? cycles.find((item) => item.collection_cycle_id === params.get('cycle') && item.collection_cycle_planning_year === ledger?.ledger_planning_year)
    : currentCycle
  const cycleId = monthly ? cycle?.collection_cycle_id : undefined
  const submissions = useAsync(() => (cycleId ? api.submissions(cycleId) : Promise.resolve([])), [cycleId])
  const targets = submissions.data?.filter(({ target }) => target.ledger_id === ledgerId && target.collection_cycle_id === cycleId && (!requestedTarget || target.cycle_target_id === requestedTarget)) ?? []
  const target = targets.length === 1 ? targets[0].target : undefined
  const fileError = file == null ? null : !file.name.toLowerCase().endsWith(ACCEPT)
    ? '.xlsx 파일만 올릴 수 있습니다.'
    : file.size > MAX_FILE_BYTES ? '20MB 이하만 올릴 수 있습니다.' : null
  const targetUnavailable = '선택한 제출 대상을 확인할 수 없습니다. 제출 현황에서 대상을 다시 확인하세요.'
  const canSubmit = !!file && !fileError && !!ledger && (monthly ? !!target && !submissions.loading && !submissions.error : !requestedTarget)
  const lineage = useAsync(() => (ledgerId ? api.lineage(ledgerId) : Promise.resolve(null)), [ledgerId])
  const pending = lineage.data?.versions.find((v) => v.document_version_workflow_status === WORKFLOW.PENDING)

  const changeTemplate = (next: string) => {
    setTemplateId(next)
    setLedgerId('')
    upload.clear()
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!canSubmit || !file || upload.busy) return
    void upload.run(async () => {
      const form = new FormData()
      form.set('file', file)
      form.set('ledger_id', ledgerId)
      form.set('template_id', templateId)
      form.set('document_version_upload_comment', comment)
      if (hasReviewFlow && boundary === 'manual') form.set('document_version_actual_through_month', String(month))
      if (monthly && target) form.set('cycle_target_id', target.cycle_target_id)
      const result = await api.upload(form).catch((error: unknown) => {
        if (error instanceof ApiError && error.code === 'DECISION_REQUIRED') {
          throw new Error('확정된 양식 설정이 없습니다. 경영기획 담당자에게 이 양식의 확정을 요청하세요.')
        }
        throw error
      })
      notify(`v${result.version.document_version_version_no}로 올렸습니다. ${result.parse_run.parse_run_candidate_cell_count}칸 가운데 ${result.parse_run.parse_run_recognized_cell_count}칸을 읽었습니다.`)
      navigate(`/versions/${result.version.document_version_id}/recognition`)
    })
  }

  return (
    <div className="upload-layout">
    {/* 올리는 동안에는 입력 폼 자리에 진행 안내를 둔다. 실패하면 입력한 내용 그대로 폼이 돌아온다. */}
    {upload.busy && <div><UploadProgress monthly={monthly} filename={file?.name ?? ''} /></div>}
    <form className="panel" onSubmit={submit} noValidate hidden={upload.busy}>
      <fieldset className="field" style={FIELDSET_STYLE}>
        <legend className="label" style={LEGEND_STYLE}>양식</legend>
        <div className="choice">
          {templates.map((t) => (
            <label key={t.template_id}><input type="radio" name="template" checked={t.template_id === templateId} onChange={() => changeTemplate(t.template_id)} />{t.template_name}</label>
          ))}
        </div>
        {!hasReviewFlow && <span className="hint">이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</span>}
      </fieldset>

      {/* 고를 원장이 없으면 나머지 입력은 접는다. 채워도 올릴 수 없는 칸을 보이지 않는다. */}
      {choices.length === 0 ? <p className="muted">이 양식으로 고를 수 있는 원장이 없습니다.</p> : <>
      <Field label="원장" hint="원장은 조직 + 양식 + 경영계획 연도입니다. 새 파일은 이 원장의 다음 버전이 됩니다.">
        {(props) => (
          <select {...props} required value={ledgerId} onChange={(event) => { setLedgerId(event.target.value); upload.clear() }}>
            <option value="">원장을 고르세요</option>
            {choices.map((l) => <option key={l.ledger_id} value={l.ledger_id}>{l.ledger_name}</option>)}
          </select>
        )}
      </Field>

      {ledger && (monthly ? (
        cycle ? <Async state={submissions}>
          {() => target
            ? <p className="hint muted">{formatMonthLong(cycle.collection_cycle_collection_month)} 회차에 제출합니다.</p>
            : <Banner tone="info">{requestedTarget || targets.length > 1 ? targetUnavailable : `이 원장은 ${formatMonthLong(cycle.collection_cycle_collection_month)} 회차의 제출 대상에 등록되어 있지 않습니다. 경영기획 담당자에게 확인하세요.`}</Banner>}
        </Async> : <Banner tone="info">{requestedTarget ? targetUnavailable : '이 원장의 계획 연도에 조회할 수 있는 회차가 없어 월별 회신을 올릴 수 없습니다. 경영기획 담당자에게 회차와 제출 대상 등록을 확인하세요.'}</Banner>
      ) : requestedTarget ? <Banner tone="info">{targetUnavailable}</Banner> : hasReviewFlow && <p className="hint muted">연초 계획 기준선을 만들기 위한 파일입니다. 회차 없이 올립니다.</p>)}

      <FileDrop file={file} invalid={fileError != null} onFile={setFile} />
      {fileError && <Banner>{fileError}</Banner>}

      {hasReviewFlow && <BoundaryField boundary={boundary} onBoundary={setBoundary} month={month} onMonth={setMonth} />}

      <Field label="업로드 코멘트" hint="이 버전을 만든 이유입니다. 계보에 그대로 보입니다.">
        {(props) => <textarea {...props} value={comment} onChange={(event) => setComment(event.target.value)} placeholder="예: 4월 추정 수정 반영" />}
      </Field>

      {pending && <Banner tone="info"><span>이 원장에 검토 대기 중인 <b>v{pending.document_version_version_no}</b>(소명 전 포함)이 있습니다. 올리면 v{pending.document_version_version_no}은 <b>대체됨</b>이 되어 검토 큐에서 빠지고 버전으로만 남습니다.</span></Banner>}
      {upload.error && <Banner><span><b>업로드되지 않았습니다.</b> {upload.error}</span></Banner>}
      <button type="submit" className="btn primary" disabled={upload.busy || !canSubmit}><Icon name="upload" size={15} />업로드</button>
      </>}
    </form>
    <AfterUpload hasReviewFlow={hasReviewFlow} monthly={monthly} />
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
