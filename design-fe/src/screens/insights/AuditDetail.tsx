import { useState, type ReactNode } from 'react'
import { STATUS_LABEL, millions, type AuditRow } from './auditModel'

const statusClass = { APPROVED: '', UNAPPROVED: 'un', REJECTED: 'rej' } as const
const SHADES = 3

function Card({ title, subtitle, label, aside, full, children }: {
  title: string; subtitle?: string; label?: string; aside?: ReactNode; full?: boolean; children: ReactNode
}) {
  return (
    <section className={full ? 'insights-card audit-full' : 'insights-card'} aria-label={label ?? title}>
      <header className="insights-card-head"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{aside}</header>
      <div className="insights-card-body">{children}</div>
    </section>
  )
}

function Source({ row }: { row: AuditRow }) {
  const found = row.items.length ? row.items.map(({ label, value }) => `${label} ${millions(value)}`).join(' · ') : '없음'
  return (
    <Card title="현업 제출 소명 원문" subtitle={`${row.org} · ${row.account}`} aside={<span className={`audit-status ${statusClass[row.status]}`}>{STATUS_LABEL[row.status]}</span>}>
      <p className="audit-quote">{row.text}</p>
      <div className="audit-meta"><span>소명에 적힌 성격 <b>{row.nature}</b></span><span>소명에서 찾은 금액 <b>{found}</b></span></div>
    </Card>
  )
}

function Composition({ row }: { row: AuditRow }) {
  const over = row.recon === 'OVER_EXPLAINED'
  const base = Math.max(Math.abs(row.gap), Math.abs(row.explained)) || 1
  const width = (value: number) => `${Math.abs(value) / base * 100}%`
  const showMissing = row.unexplained !== 0 && !over
  const coverage = row.coverage === null ? '—' : `${row.coverage.toFixed(1)}%`
  return (
    <Card title={`원장 갭 구성 · ${row.org} · ${row.account}`} label="원장 갭 구성" subtitle="부호는 손익 영향 기준" aside={<span className="insights-unit">단위: 백만원</span>}>
      <div className={over ? 'audit-stack-wrap marked' : 'audit-stack-wrap'}>
        <div className="audit-stack">
          {row.items.map((item, index) => <div key={item.raw} className={`shade-${index % SHADES}`} style={{ width: width(item.value) }} title={`${item.raw} ${millions(item.value)}`}>{millions(item.value)}</div>)}
          {showMissing && <div className="hatch" style={{ width: width(row.unexplained) }}>{millions(row.unexplained)}</div>}
        </div>
        {over && <div className="audit-gap-mark" style={{ left: width(row.gap) }}><span>원장 갭 {millions(row.gap)}</span></div>}
      </div>
      <p className="audit-eq">{over
        ? <>소명 합계 {millions(row.explained)} ({coverage})가 원장 갭 <b>{millions(row.gap)}</b>보다 <span className="loss">{millions(row.unexplained, false)} 많습니다</span></>
        : <>원장 갭 <b>{millions(row.gap)}</b> = 소명 {millions(row.explained)} ({coverage}) + 미확인 <span className="loss">{millions(row.unexplained)}</span></>}</p>
      <div className="audit-keys">
        {row.items.map((item, index) => <span key={item.raw}><i className={`shade-${index % SHADES}`} />{item.label} {millions(item.value)}</span>)}
        {showMissing && <span><i className="hatch" />미확인 {millions(row.unexplained)}</span>}
      </div>
    </Card>
  )
}

function Questions({ row }: { row: AuditRow }) {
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
      setMessage('복사할 수 없습니다. 질문을 직접 선택해 복사해 주세요.')
    }
  }
  const toggle = (index: number, on: boolean) => setPicked(on ? [...picked, index] : picked.filter(item => item !== index))
  return (
    <Card full title="확인 필요 사항과 보완 질문" subtitle="체크한 질문만 복사됩니다. 메신저나 메일에 붙여 넣어 담당자에게 보내세요.">
      <ul className="audit-findings">{row.findings.map(finding => <li key={finding}>{finding}</li>)}</ul>
      {row.questions.length > 0 ? <ul className="audit-questions">
        {row.questions.map((question, index) => <li key={question}><label><input type="checkbox" checked={picked.includes(index)} onChange={event => toggle(index, event.target.checked)} /><span>{question}</span></label></li>)}
      </ul> : <p className="audit-empty">분석 서비스가 만든 보완 질문이 없습니다.</p>}
      <div className="audit-actions">
        <button type="button" className="btn primary" disabled={!row.questions.length} onClick={() => void copy()}>선택한 질문 복사</button>
        <span role="status">{message}</span>
      </div>
      <p className="monthly-foot">판정은 참고용이며 소명을 자동으로 승인·반려하지 않습니다.</p>
    </Card>
  )
}

function Matched({ row }: { row: AuditRow }) {
  return (
    <Card full title="원장 대사 결과" subtitle={`${row.org} · ${row.account}`} aside={<span className="insights-unit">단위: 백만원</span>}>
      <dl className="audit-metrics">
        <div><dt>원장 갭</dt><dd className={row.gap < 0 ? 'loss' : 'gain'}>{millions(row.gap)}</dd></div>
        <div><dt>미소명</dt><dd>{millions(row.unexplained)}</dd></div>
        <div><dt>검증 커버율</dt><dd>{row.coverage === null ? '—' : `${row.coverage.toFixed(0)}%`}</dd></div>
      </dl>
      <div className="audit-bar-label">원장 기준 갭 (100%)</div><div className="audit-bar full"><i style={{ width: '100%' }} /></div>
      <div className="audit-bar-label">검증 커버율</div><div className="audit-bar"><i style={{ width: `${Math.min(100, row.coverage ?? 0)}%` }} /></div>
      <p className="audit-meta">제출 성격 <b>{row.nature}</b></p>
    </Card>
  )
}

export function AuditDetail({ row }: { row: AuditRow }) {
  if (row.ok) return (
    <div className="audit-grid">
      <Matched row={row} />
      <div className="audit-full"><Source row={row} /></div>
      <Card full title="확인 필요 사항과 보완 질문"><p>확인할 사항이 없습니다. 소명 금액이 원장 갭과 일치하고, 논리 결함(동어반복·추상 표현)이 발견되지 않았습니다.</p></Card>
    </div>
  )
  return (
    <div className="audit-grid">
      <Composition row={row} />
      <Source row={row} />
      <Questions key={row.id} row={row} />
    </div>
  )
}
