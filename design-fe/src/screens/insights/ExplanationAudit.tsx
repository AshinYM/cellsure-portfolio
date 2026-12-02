import { useState } from 'react'
import { formatMonthLong } from '../../domain/format'
import { useToast } from '../../components/ui'
import { auditExamples } from './auditData'
import { ChoiceGroup, Metrics, Panel, Unit, amount, amountTone, delta } from './ui'

type Sample = (typeof auditExamples)[number]

function AuditSummary({ sample }: { sample: Sample }) {
  return (
    <Panel title="원장 대사 결과" subtitle={sample.subject} unit>
      <div className="insights-card-body">
        <Metrics items={[
          { label: '원장 갭', value: delta(sample.target), tone: amountTone(sample.target) },
          { label: '미소명', value: delta(sample.unexplained), tone: amountTone(sample.unexplained) },
          { label: '검증 커버율', value: `${sample.coverage}%` },
        ]} />
        <div className="insights-reconciliation">
          <div><span>원장 기준 갭 (100%)</span><div className="insights-coverage baseline" aria-hidden="true"><span /></div></div>
          <div><span>검증 커버율</span>
            <div className="insights-coverage" role="progressbar" aria-label="검증 커버율" aria-valuenow={sample.coverage}>
              <span style={{ width: `${sample.coverage}%` }} />
            </div>
          </div>
        </div>
        <p className="insights-note">제출 성격 <strong>{sample.claim}</strong> · 감사 판정 <strong>{sample.finding}</strong></p>
      </div>
    </Panel>
  )
}

function History({ history }: Pick<Sample, 'history'>) {
  const [index, setIndex] = useState(0)
  const selected = history[index]
  return (
    <Panel title="최근 12개월 소명 이력">
      <div className="insights-card-body">
        {!selected ? <p className="muted">반복 일회성이나 미해소 이월 경고 이력이 없습니다.</p> : (
          <>
            <div className="insights-history" role="group" aria-label="소명 이력 월 선택">
              {history.map(({ month }, position) => (
                <button key={month} type="button" className="btn" aria-pressed={index === position} onClick={() => setIndex(position)}>{formatMonthLong(month)}</button>
              ))}
            </div>
            <div className="insights-detail" aria-live="polite">
              <Unit />
              <Metrics items={[{ label: '원장 갭', value: delta(selected.gap), tone: amountTone(selected.gap) }, { label: '유사도', value: selected.similarity }]} />
              <p>{selected.source}</p>
            </div>
          </>
        )}
      </div>
    </Panel>
  )
}

function Followup({ sample }: { sample: Sample }) {
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState(sample.questions)
  const toast = useToast()
  async function copyQuestions() {
    const hasAmount = selected.some((text) => text.includes(delta(sample.target)) || text.includes(delta(sample.unexplained)))
    const text = [...(hasAmount ? ['단위: 천원'] : []), ...selected].join('\n')
    try {
      await navigator.clipboard.writeText(text)
      toast(`보완 질문 ${selected.length}건을 복사했습니다.`)
    } catch {
      toast('복사할 수 없습니다. 화면에서 질문을 선택해 복사해 주세요.')
    }
  }
  return (
    <Panel title="AI 반증 가설 및 보완 질의서">
      <div className="insights-card-body">
        {!sample.questions.length ? <p>탐지된 결함이 없습니다.</p> : open ? (
          <>
            <Unit />
            <ul className="insights-list">{sample.defects.map((item) => <li key={item}>{item}</li>)}</ul>
            <fieldset className="insights-questions">
              <legend>보완 질문</legend>
              {sample.questions.map((question) => <label key={question}>
                <input type="checkbox" checked={selected.includes(question)} onChange={(event) =>
                  setSelected(event.target.checked ? sample.questions.filter((item) => item === question || selected.includes(item)) : selected.filter((item) => item !== question))} />
                {question}
              </label>)}
            </fieldset>
            <button className="btn" type="button" disabled={!selected.length} onClick={() => void copyQuestions()}>선택 질문 복사</button>
          </>
        ) : <button className="btn primary" type="button" onClick={() => setOpen(true)}>원장·이력 확인 완료 · 보완 질문 열기</button>}
      </div>
    </Panel>
  )
}

function ExplanationSource({ sample }: { sample: Sample }) {
  const markdown = [
    `## [소명 검증] ${sample.subject} (2026.10)`,
    ...(sample.unexplained && sample.amounts.length ? ['단위: 천원', `- 미소명: ${delta(sample.unexplained)}`] : []),
    `- 정합성: ${sample.label} (검증 커버율 ${sample.coverage}%)`,
    `- 감사: ${sample.finding}`,
  ].join('\n')
  return (
    <Panel title="현업 제출 소명 원문" subtitle={sample.subject} unit={sample.amounts.length > 0}>
      <div className="insights-card-body">
        <p>{sample.reported}</p>
        {sample.amounts.length > 0 && <Metrics items={sample.amounts.map(({ label, value }) => ({ label, value: amount(value) }))} />}
        <details className="insights-source">
          <summary>Markdown 원문</summary>
          <pre>{markdown}</pre>
        </details>
      </div>
    </Panel>
  )
}

export function ExplanationAudit() {
  const [id, setId] = useState(auditExamples[0].id)
  const sample = auditExamples.find((item) => item.id === id) ?? auditExamples[0]
  return (
    <>
      <ChoiceGroup label="소명 검증 예시" options={auditExamples} selected={id} onChange={setId} />
      <div className="insights-view" key={sample.id}>
        <AuditSummary sample={sample} />
        <div className="insights-split">
          <ExplanationSource sample={sample} />
          <History history={sample.history} />
        </div>
        <Followup sample={sample} />
      </div>
    </>
  )
}
