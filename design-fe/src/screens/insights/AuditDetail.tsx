import { NEGATIVE_SIGN } from '../../domain/format'
import { useState } from 'react'
import { auditDifference, STATUS_LABEL, thousands, type AuditRow } from './auditModel'
import { Unit } from './ui'

function Amounts({ row }: { row: AuditRow }) {
  const difference = auditDifference(row)
  const explained = row.range ? row.range.map(value => thousands(value)).join(' ~ ') : thousands(row.explained)
  return (
    <section className="audit-amounts" aria-label="원장 대사 결과">
      <div className="audit-block-head"><h3>원장 대사 결과</h3><Unit /></div>
      <dl className="audit-metrics">
        <div><dt>원장 갭</dt><dd>{thousands(row.gap)}</dd></div>
        <div><dt>{row.range ? '소명 금액 범위' : '소명 금액'}</dt><dd>{explained}</dd></div>
        <div className={row.unexplained ? 'audit-metric-alert' : undefined}>
          <dt>{difference.label}</dt><dd>{difference.value}</dd>
        </div>
      </dl>
      {row.coverage !== null && row.coverage >= 0 && !row.range && !row.directionConflict && row.recon !== 'SIGN_MISMATCH' &&
        <p className="audit-meta">원장 갭 대비 소명 금액 <strong>{row.coverage.toFixed(1).replace(/^-/, NEGATIVE_SIGN)}%</strong></p>}
    </section>
  )
}

function Source({ row }: { row: AuditRow }) {
  return (
    <section className="audit-document" aria-label="제출 소명 원문">
      <div className="audit-block-head"><h3>제출 소명 원문</h3></div>
      <blockquote className="audit-quote">{row.text}</blockquote>
      <p className="audit-meta">변동 성격 <strong>{row.nature}</strong></p>
      {row.excerpts.length > 0 && (
        <details className="audit-excerpts">
          <summary>소명에 적힌 금액 구절 {row.excerpts.length}건</summary>
          <ul>{row.excerpts.map(excerpt => <li key={excerpt}>{excerpt}</li>)}</ul>
        </details>
      )}
    </section>
  )
}

function Review({ row }: { row: AuditRow }) {
  const [picked, setPicked] = useState<readonly number[]>(() => row.questions.map((_, index) => index))
  const [message, setMessage] = useState('')
  async function copy() {
    if (!picked.length) { setMessage('복사할 질문을 하나 이상 고르세요.'); return }
    const chosen = row.questions.filter((_, index) => picked.includes(index))
    const text = [`[${row.org} · ${row.account}] 소명 보완 요청`, ...chosen.map((question, index) => `${index + 1}. ${question}`)].join('\n')
    try {
      await navigator.clipboard.writeText(text)
      setMessage(`질문 ${chosen.length}개를 복사했습니다.`)
    } catch {
      setMessage('질문을 직접 선택해 복사해 주세요.')
    }
  }
  const toggle = (index: number, on: boolean) => {
    setPicked(on ? [...picked, index] : picked.filter(item => item !== index))
    setMessage('')
  }
  return (
    <section className="audit-review" aria-label="확인 사항과 보완 질문">
      <div className="audit-block-head"><h3>확인 사항</h3></div>
      {row.ok ? <p className="audit-meta">{row.range ? '원장 갭이 소명 금액 범위에 들어옵니다.' : '확인할 사항이 없습니다.'}</p> : (
        <>
          <ul className="audit-issues">{row.badges.map(badge => <li key={badge}>{badge}</li>)}</ul>
          {row.findings.length > 0 && <ul className="audit-findings">{row.findings.map(finding => <li key={finding}>{finding}</li>)}</ul>}
        </>
      )}
      {row.questions.length > 0 && (
        <div className="audit-followups">
          <div className="audit-block-head"><h3>보완 질문</h3></div>
          <ul className="audit-questions">
            {row.questions.map((question, index) => <li key={index}><label><input type="checkbox" checked={picked.includes(index)} onChange={event => toggle(index, event.target.checked)} /><span>{question}</span></label></li>)}
          </ul>
          <div className="audit-actions">
            <button type="button" className="btn primary" onClick={() => void copy()}>선택한 질문 복사</button>
            <span role="status">{message}</span>
          </div>
        </div>
      )}
    </section>
  )
}

export function AuditDetail({ row }: { row: AuditRow }) {
  return (
    <section className="insights-card audit-detail" aria-label="선택한 소명 검토">
      <header className="insights-card-head audit-detail-head">
        <h2>{row.org} · {row.account}</h2>
        <dl className="audit-detail-state">
          <div><dt>승인 상태</dt><dd className={`audit-status audit-status-${row.status.toLowerCase()}`}>{STATUS_LABEL[row.status]}</dd></div>
          <div><dt>검증 결과</dt><dd className={row.ok ? 'audit-status audit-status-matched' : 'audit-status audit-status-issue'}>
            {row.ok ? row.range ? '범위 일치' : '정상 일치' : '확인 필요'}
          </dd></div>
        </dl>
      </header>
      <div className="insights-card-body">
        <Amounts row={row} />
        <div className="audit-evidence">
          <Source row={row} />
          <Review row={row} />
        </div>
      </div>
    </section>
  )
}
