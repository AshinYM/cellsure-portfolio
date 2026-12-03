import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api } from '../../api/endpoints'
import { useAsync } from '../../app/hooks'
import { useCurrentCycle, useSession } from '../../app/session'
import { Async, Empty, Field } from '../../components/ui'
import { formatMonthLong } from '../../domain/format'
import { AnnualChart } from './AnnualChart'
import { demoCases, fromInsights, methodText, totals, type AnnualCase } from './annualModel'
import { Panel, millions } from './ui'
import './annual.css'

function Summary({ item }: { item: AnnualCase }) {
  const sum = totals(item)
  const shown = (value: number | null) => value === null ? '—' : millions(value, false)
  return (
    <Panel title={item.title} subtitle={`${item.org} · ${item.account}`} unit="백만원">
      <div className="insights-card-body">
        <dl className="annual-metrics">
          <div><dt>{item.planYear}년 제출 계획 합계</dt><dd>{shown(sum.plan)}</dd></div>
          <div><dt>기준선 합계</dt><dd>{shown(sum.baseline)}</dd></div>
          <div><dt>계획 − 기준선</dt><dd className={sum.diff === null ? undefined : sum.diff < 0 ? 'loss' : 'gain'}>
            {sum.diff === null ? '—' : <>{millions(sum.diff)} <small>({sum.rate === null ? '—' : `${sum.rate > 0 ? '+' : sum.rate < 0 ? '−' : ''}${Math.abs(sum.rate).toFixed(1)}%`})</small></>}
          </dd></div>
        </dl>
        {item.flags.length > 0 && <div className="annual-flags">{item.flags.map(({ text, info }) => <span key={text} className={info ? 'annual-flag info' : 'annual-flag'}>{text}</span>)}</div>}
        <p className="annual-advice">{item.advice}</p>
      </div>
    </Panel>
  )
}

function Trend({ item }: { item: AnnualCase }) {
  return (
    <Panel title={`${item.actualYear}년 실적과 ${item.planYear}년 제출 계획`} subtitle={`왼쪽은 ${item.actualYear}년 1~12월 실적, 오른쪽은 ${item.planYear}년 기준선과 제출 계획입니다.`} unit="백만원">
      <div className="insights-card-body">
        <div className="annual-legend"><span><i />{item.actualYear}년 실적</span><span><i className="base" />기준선</span><span><i className="band" />참고 범위(80%)</span><span><i className="dia" />{item.planYear}년 제출 계획</span></div>
        <div className="insights-scroll"><AnnualChart item={item} /></div>
        <div className="annual-note" role="note"><b>기준선 산출 방식:</b> {methodText(item)}</div>
      </div>
    </Panel>
  )
}

function Evidence({ item }: { item: AnnualCase }) {
  return (
    <Panel title="제안 근거" subtitle={`이 계정에 대해 ${item.actualYear}년에 제출된 소명 원문입니다.`}>
      <div className="insights-card-body">
        {item.cites.length ? <ul className="annual-cites">
          {item.cites.map(cite => (
            <li key={cite.ref}>
              <span className="annual-ref">{cite.ref}</span>
              <span className="annual-quote">{cite.quote}{cite.status && <span className="annual-status">{cite.status}</span>}</span>
              <span className="annual-month">{cite.month} · {item.org} · {item.account}</span>
            </li>
          ))}
        </ul> : <p className="annual-empty">이 계정에 연결된 소명 근거가 없습니다.</p>}
      </div>
    </Panel>
  )
}

function Review({ items }: { items: readonly AnnualCase[] }) {
  const [picked, setPicked] = useState(items[0]?.id)
  const item = items.find(({ id }) => id === picked) ?? items[0]
  if (!item) return <Empty title="조회 가능한 실적과 제출 계획이 없습니다">이 회차 기준으로 승인된 실적 또는 차년도 계획 제출이 들어오면 표시합니다.</Empty>
  return (
    <>
      <div className="annual-cases" role="group" aria-label="검토할 계정">
        <Field label="조직">
          {props => <select {...props} value={item.org} onChange={event => setPicked(items.find(option => option.org === event.target.value)?.id ?? item.id)}>
            {[...new Set(items.map(option => option.org))].map(org => <option key={org} value={org}>{org}</option>)}
          </select>}
        </Field>
        <Field label="계정">
          {props => <select {...props} value={item.id} onChange={event => setPicked(event.target.value)}>
            {items.filter(option => option.org === item.org).map(option => <option key={option.id} value={option.id}>{option.account}</option>)}
          </select>}
        </Field>
        <small>{item.label}</small>
      </div>
      <Summary item={item} />
      <Trend item={item} />
      <Evidence item={item} />
    </>
  )
}

function LiveReview() {
  const { cycles } = useSession()
  const defaultCycle = useCurrentCycle()
  const [params, setParams] = useSearchParams()
  const cycle = cycles.find(item => item.collection_cycle_id === params.get('cycle_id')) ?? defaultCycle
  const cycleId = cycle?.collection_cycle_id
  const state = useAsync(() => cycleId ? api.annualInsights(cycleId) : Promise.resolve(null), [cycleId])
  if (!cycle) return <Empty title="조회할 회차가 없습니다" />
  const choose = (value: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    next.set('cycle_id', value)
    return next
  })
  return (
    <>
      <div className="annual-cycle">
        <Field label="실적 종료 회차">
          {props => <select {...props} value={cycleId} onChange={event => choose(event.target.value)}>
            {cycles.map(item => <option key={item.collection_cycle_id} value={item.collection_cycle_id}>{formatMonthLong(item.collection_cycle_collection_month)}</option>)}
          </select>}
        </Field>
      </div>
      <Async state={state}>{data => data && <Review key={cycleId} items={fromInsights(data)} />}</Async>
    </>
  )
}

export function AnnualPlan() {
  const [demo, setDemo] = useState(false)
  return (
    <div className="annual">
      <div className="insights-view-head">
        <span className="chip">{demo ? '합성 데이터 · 2026년 12월 마감 · 2027년 계획 검토' : '원장 데이터'}</span>
        <div className="annual-head-tools">
          <button type="button" className="btn" onClick={() => setDemo(!demo)}>{demo ? '원장 데이터 보기' : '합성 예시 보기'}</button>
          <Link to="/agent?view=report&kind=annual" className="btn">리포트 초안 열기</Link>
        </div>
      </div>
      {demo ? <Review items={demoCases} /> : <LiveReview />}
    </div>
  )
}
