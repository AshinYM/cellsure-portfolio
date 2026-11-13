import { useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import { MOCK_SAMPLES } from '../api/mock/shared'
import type { Ledger } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Empty, Field, Page, useAction } from '../components/ui'
import { WORKFLOW, WORKFLOW_SCOPE } from '../domain/codes'

const MONTHS = Array.from({ length: 12 }, (_, index) => index + 1)
const ACCEPT = '.xlsx,.xlsb'

const LEGEND_STYLE = { padding: 0, marginBottom: 4, fontSize: 12, fontWeight: 600 }
const FIELDSET_STYLE = { border: 0, padding: 0, margin: '0 0 14px' }

function FileDrop({ file, onFile }: { file: File | null; onFile: (file: File | null) => void }) {
  const [isOver, setIsOver] = useState(false)
  const drop = (event: DragEvent) => {
    event.preventDefault()
    setIsOver(false)
    onFile(event.dataTransfer.files[0] ?? null)
  }
  return (
    <div className="field">
      <span className="label">파일</span>
      <label className="dropzone" data-over={isOver || undefined} onDragOver={(event) => { event.preventDefault(); setIsOver(true) }} onDragLeave={() => setIsOver(false)} onDrop={drop}>
        <input className="sr-only" type="file" accept={ACCEPT} aria-label="회신 파일" onChange={(event) => onFile(event.target.files?.[0] ?? null)} />
        {file ? <><b>{file.name}</b><span className="muted">다른 파일로 바꾸려면 누르거나 끌어 놓으세요</span></> : <><b>회신 엑셀을 끌어 놓거나 눌러서 고르세요</b><span className="muted">.xlsx · .xlsb</span></>}
      </label>
    </div>
  )
}

/** 목 서버에서만 보인다. 실제 엑셀 없이 합성 파일을 넣어 인식 결과·오류 흐름을 확인한다. */
function SampleFiles({ onFile }: { onFile: (file: File) => void }) {
  return (
    <div className="row-actions" style={{ margin: '-6px 0 14px' }}>
      <span className="muted">합성 파일 넣기</span>
      {MOCK_SAMPLES.map((sample) => <button key={sample.name} type="button" className="btn" onClick={() => onFile(new File([sample.content], sample.name))}>{sample.text}</button>)}
    </div>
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
  const { templates, orgName, mock } = useSession()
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

  const template = templates.find((t) => t.template_id === templateId)
  const hasReviewFlow = template?.template_workflow_scope === WORKFLOW_SCOPE.FULL
  const choices = ledgers.filter((l) => l.template_id === templateId)
  const lineage = useAsync(() => (ledgerId ? api.lineage(ledgerId) : Promise.resolve(null)), [ledgerId])
  const pending = lineage.data?.versions.find((v) => v.document_version_workflow_status === WORKFLOW.PENDING)

  const changeTemplate = (next: string) => {
    setTemplateId(next)
    setLedgerId('')
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!file || !ledgerId) return
    void upload.run(async () => {
      const form = new FormData()
      form.set('file', file)
      form.set('ledger_id', ledgerId)
      form.set('template_id', templateId)
      form.set('document_version_upload_comment', comment)
      if (hasReviewFlow && boundary === 'manual') form.set('document_version_actual_through_month', String(month))
      const result = await api.upload(form)
      navigate(`/versions/${result.version.document_version_id}/recognition`)
    })
  }

  return (
    <form className="narrow panel" onSubmit={submit} noValidate>
      <fieldset className="field" style={FIELDSET_STYLE}>
        <legend className="label" style={LEGEND_STYLE}>양식</legend>
        <div className="choice">
          {templates.map((t) => (
            <label key={t.template_id}><input type="radio" name="template" checked={t.template_id === templateId} onChange={() => changeTemplate(t.template_id)} />{t.template_name}</label>
          ))}
        </div>
        {!hasReviewFlow && <span className="hint">이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</span>}
      </fieldset>

      <Field label="원장" hint="원장은 조직 + 양식 + 경영계획 연도입니다. 새 파일은 이 원장의 다음 버전이 됩니다.">
        {(props) => (
          <select {...props} required value={ledgerId} onChange={(event) => setLedgerId(event.target.value)}>
            <option value="">원장을 고르세요</option>
            {choices.map((l) => <option key={l.ledger_id} value={l.ledger_id}>{orgName(l.organization_id)} · {l.ledger_planning_year} — {l.ledger_name}</option>)}
          </select>
        )}
      </Field>
      {choices.length === 0 && <p className="muted" style={{ margin: '-8px 0 14px' }}>이 양식으로 고를 수 있는 원장이 없습니다.</p>}

      <FileDrop file={file} onFile={setFile} />
      {mock && <SampleFiles onFile={setFile} />}

      {hasReviewFlow && <BoundaryField boundary={boundary} onBoundary={setBoundary} month={month} onMonth={setMonth} />}

      <Field label="업로드 코멘트" hint="이 버전을 만든 이유입니다. 계보에 그대로 보입니다.">
        {(props) => <textarea {...props} value={comment} onChange={(event) => setComment(event.target.value)} placeholder="예: 4월 추정 수정 반영" />}
      </Field>

      {pending && <Banner tone="info">이 원장에 검토 대기 중인 <b>v{pending.document_version_version_no}</b>이 있습니다. 올리면 v{pending.document_version_version_no}은 <b>대체됨</b>이 되어 검토 큐에서 빠지고 버전으로만 남습니다.</Banner>}
      {upload.error && <Banner><span><b>업로드되지 않았습니다.</b> {upload.error}</span></Banner>}
      <button type="submit" className="btn primary" disabled={upload.busy || !file || !ledgerId}><Icon name="upload" size={15} />{upload.busy ? '올리고 읽는 중…' : '업로드'}</button>
    </form>
  )
}

/** 파일 업로드(UI-03). 올리면 인식 결과로 넘어간다. */
export function Upload() {
  const state = useAsync(() => api.ledgers(), [])
  return (
    <Page title="파일 업로드" purpose="숫자를 채운 회신 엑셀을 원장의 새 버전으로 올립니다. 숫자는 화면에서 고치지 않고, 엑셀을 고쳐 다시 올립니다.">
      <Async state={state}>
        {(ledgers) => (ledgers.length === 0 ? <Empty title="올릴 수 있는 원장이 없습니다"><p>담당 조직이 지정되어 있는지 경영기획에 확인하세요.</p></Empty> : <UploadForm ledgers={ledgers} />)}
      </Async>
    </Page>
  )
}
