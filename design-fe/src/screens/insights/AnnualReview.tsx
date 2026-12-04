import { useMemo, useState } from 'react'
import { Empty, Field } from '../../components/ui'
import { formatMonthLong, NEGATIVE_SIGN } from '../../domain/format'
import { AnnualChart } from './AnnualChart'
import { baselineLabel, methodText, rankForReview, submissionLabel, type AnnualCase, type AnnualReviewRow } from './annualModel'
import { Panel, thousands, Unit } from './ui'

const FIRST_ITEMS = 5
const ALL_PAGE_SIZE = 10
const TOP_MONTHS = 3
const shownAmount = (value: number | null) => value === null ? '—' : thousands(value, false)

export function AnnualReview({ items }: { items: readonly AnnualCase[] }) {
  const ranked = useMemo(() => rankForReview(items), [items])
  const [orgId, setOrgId] = useState('')
  const [showAll, setShowAll] = useState(false)
  const [page, setPage] = useState(0)
  const [picked, setPicked] = useState('')
  const organizations = new Map(items.map(({ orgId, org }) => [orgId, org]))
  const filtered = orgId ? ranked.filter(({ item }) => item.orgId === orgId) : ranked
  const size = showAll ? ALL_PAGE_SIZE : FIRST_ITEMS
  const pageCount = Math.max(1, Math.ceil(filtered.length / size))
  const currentPage = Math.min(page, pageCount - 1)
  const start = currentPage * size
  const visible = filtered.slice(start, start + size)
  const selected = visible.find(({ item }) => item.id === picked) ?? visible[0]

  if (!selected) return <Empty title="조회 가능한 실적과 제출 계획이 없습니다">승인된 실적 또는 차년도 계획이 제출되면 여기에서 볼 수 있습니다.</Empty>
  return (
    <>
      <Panel title="검토할 조직·계정" unit>
        <div className="insights-card-body annual-list">
          <div className="annual-list-toolbar">
            <Field label="조직">
              {props => <select {...props} value={orgId} onChange={event => { setOrgId(event.target.value); setPage(0) }}>
                <option value="">전체 조직</option>
                {[...organizations].map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              </select>}
            </Field>
            {filtered.length > FIRST_ITEMS && (
              <button type="button" className="btn" onClick={() => { setShowAll(!showAll); setPage(0) }}>
                {showAll ? '우선 검토 5개 보기' : `전체 ${filtered.length}개 보기`}
              </button>
            )}
          </div>
          <ReviewTable rows={visible} selectedId={selected.item.id} onPick={setPicked} />
          {showAll && pageCount > 1 && <nav className="annual-pagination" aria-label="검토 목록 페이지">
            <span className="muted" aria-live="polite">{start + 1}–{start + visible.length} / {filtered.length}</span>
            <button type="button" className="btn" disabled={currentPage === 0} onClick={() => setPage(currentPage - 1)}>이전</button>
            <button type="button" className="btn" disabled={currentPage + 1 === pageCount} onClick={() => setPage(currentPage + 1)}>다음</button>
          </nav>}
        </div>
      </Panel>
      <Comparison key={selected.item.id} row={selected} />
      <PlanningChecks row={selected} />
    </>
  )
}

function ReviewTable({ rows, selectedId, onPick }: {
  rows: AnnualReviewRow[]; selectedId: string; onPick: (id: string) => void
}) {
  return (
    <div className="insights-scroll annual-table-wrap">
      <table className="data annual-review-table" aria-label="차년도 계획 검토 목록">
        <thead>
          <tr><th scope="col">조직</th><th scope="col">계정</th><th scope="col" className="num">계획 − 기준선</th><th scope="col" className="num" aria-sort="descending">이탈 월수</th><th scope="col">제출 상태</th></tr>
        </thead>
        <tbody>
          {rows.map(({ item, amounts, departures }) => (
            <tr key={item.id} data-selected={item.id === selectedId}>
              <td><button type="button" className="annual-account" aria-label={`${item.org} 조직 · ${item.account}`} aria-pressed={item.id === selectedId}
                aria-controls="annual-comparison annual-checks" onClick={() => onPick(item.id)}>{item.org}</button></td>
              <th scope="row"><button type="button" className="annual-account" aria-label={`${item.org} · ${item.account}`} aria-pressed={item.id === selectedId}
                aria-controls="annual-comparison annual-checks" onClick={() => onPick(item.id)}>{item.account}</button></th>
              <td className="num">
                {amounts.diff === null ? <span className="muted">{baselineLabel(item)}</span> : thousands(amounts.diff)}
              </td>
              <td className={departures?.length ? 'num annual-outside' : 'num'}>{departures ? `${departures.length} / 12개월` : '—'}</td>
              <td className={item.submissionStatus === 'NOT_SUBMITTED' ? 'muted' : undefined}>{submissionLabel(item)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Comparison({ row }: { row: AnnualReviewRow }) {
  const { item, amounts, departures } = row
  const historyEnd = formatMonthLong(item.actualMonths.at(-1))
  const subtitle = `실적 ${formatMonthLong(item.actualMonths[0])}~${historyEnd} · ${item.planYear}년 제출 계획 ${submissionLabel(item)}`
  return (
    <div id="annual-comparison" className="annual-detail">
      <Panel title={`${item.org} · ${item.account}`} subtitle={subtitle} unit>
        <div className="insights-card-body">
          <dl className="annual-metrics">
            <div><dt>제출 계획 합계</dt><dd>{shownAmount(amounts.plan)}</dd></div>
            <div><dt>기준선 합계</dt><dd>{shownAmount(amounts.baseline)}</dd></div>
            <div><dt>계획 − 기준선</dt><dd>{amounts.diff === null ? '—' : thousands(amounts.diff)}
              {amounts.rate !== null && <small> {amounts.rate === 0 ? '(0.0%)' : `(${amounts.rate < 0 ? NEGATIVE_SIGN : '+'}${Math.abs(amounts.rate).toFixed(1)}%)`}</small>}
            </dd></div>
          </dl>
          <div className="annual-legend">
            <span><i />확정 실적</span>
            {item.baseline && <span><i className="base" />통계 기준선</span>}
            {item.low && item.high && <span><i className="band" />참고 범위(80%)</span>}
            <span><i className="plan" />제출 계획</span>
          </div>
          <div className="insights-scroll"><AnnualChart item={item} /></div>
          <div className="annual-note" role="note" aria-label="기준선 산출 방식">
            <p>{methodText(item)}</p>
            {item.baselineNotice && <p><strong>기준선 안내</strong> {item.baselineNotice}</p>}
          </div>
          {departures !== null && <DepartureTable rows={departures} />}
        </div>
      </Panel>
    </div>
  )
}

function DepartureTable({ rows }: { rows: NonNullable<AnnualReviewRow['departures']> }) {
  const [expanded, setExpanded] = useState(false)
  return (
    <section className="annual-departures" aria-label="주요 이탈 월">
      <div className="annual-section-heading"><h3>주요 이탈 월</h3>{rows.length > 0 && <Unit />}</div>
      {rows.length === 0 ? <p className="muted">제출 계획 12개월이 모두 참고 범위 안에 있습니다.</p> : (
        <>
          <div className="insights-scroll annual-table-wrap">
            <table className="data annual-month-table" aria-label="주요 이탈 월">
              <thead>
                <tr><th scope="col">월</th><th scope="col" className="num">제출 계획</th><th scope="col" className="num">기준선</th><th scope="col" className="num">참고 범위</th><th scope="col">비교</th></tr>
              </thead>
              <tbody>
                {rows.slice(0, expanded ? rows.length : TOP_MONTHS).map(month => (
                  <tr key={month.month}>
                    <th scope="row">{month.month}월</th>
                    <td className="num">{shownAmount(month.plan)}</td>
                    <td className="num">{shownAmount(month.baseline)}</td>
                    <td className="num">{shownAmount(month.low)} ~ {shownAmount(month.high)}</td>
                    <td className="annual-outside">참고 범위 {month.direction}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {rows.length > TOP_MONTHS && (
            <button type="button" className="btn annual-more-months" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              {expanded ? '주요 이탈 월만 보기' : `이탈 월 ${rows.length}개 모두 보기`}
            </button>
          )}
        </>
      )}
    </section>
  )
}

function PlanningChecks({ row }: { row: AnnualReviewRow }) {
  const { item, departures } = row
  const hasAdvice = item.causes.some(cause => cause.advice.length > 0)
  return (
    <div id="annual-checks" className="annual-detail">
      <Panel title="경영기획이 확인할 사항">
        <div className="insights-card-body annual-checks">
          {item.historicalPattern && <p className="muted">{item.historicalPattern}</p>}
          {!hasAdvice && Boolean(departures?.length) && <p>참고 범위를 벗어난 월의 편성 가정과 금액 산정 근거를 확인하세요.</p>}
          {item.causes.length === 0 && <p className="muted">승인 소명에서 확인된 반복 원인이 없습니다.</p>}
          {item.causes.map(cause => (
            <article key={cause.id} className="annual-cause">
              <div className="annual-section-heading"><h3>{cause.summary}</h3><span className="muted">반복 {cause.repeatMonths}개월</span></div>
              {cause.advice.map((advice, index) => <p key={index}>{advice}</p>)}
              {cause.cites.length === 0 ? <p className="muted">연결된 승인 소명 원문이 없습니다.</p> : (
                <ul className="annual-cites" aria-label="승인 소명 근거">
                  {cause.cites.map(cite => (
                    <li key={cite.ref}>
                      <time dateTime={cite.month}>{formatMonthLong(cite.month)}</time>
                      <blockquote>{cite.quote}</blockquote>
                    </li>
                  ))}
                </ul>
              )}
            </article>
          ))}
        </div>
      </Panel>
    </div>
  )
}
