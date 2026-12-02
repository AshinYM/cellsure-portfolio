import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from '@astryxdesign/core/Table'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { ReasonView, Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { Icon } from '../components/Icon'
import { Async, Banner, Delta, Empty, Page } from '../components/ui'
import { DeltaBar, Progress, Stat, Stats } from '../components/viz'
import { GAP_KIND } from '../domain/codes'
import { accountPolarity, formatAmount, formatDelta, formatDeltaRate, formatMonth, formatMonthLong, joinKept, keepTogether } from '../domain/format'
import { reviewPath, sizeOf, toGaps, widest, type Back, type Comparison, type Gap } from '../domain/gapOverview'
import { splitRevisions } from '../domain/marks'

const BASES = [
  // 비우면 API가 저장된 두 갭(계획 대비·추정 변경)을 준다. PLAN을 보내면 계획비만 와서 추정 변경이 빠진다.
  { code: '', text: '쓰지 않음' },
  { code: 'MOM', text: '전월 대비' },
  { code: 'QOQ', text: '전분기 대비' },
  { code: 'YOY_MONTH', text: '전년 동월 대비' },
  { code: 'YOY_QUARTER', text: '전년 동분기 대비' },
]

/** 두 가지 갭: 연초 계획과의 차이(보고용)와 직전 승인본 추정과의 차이(협업 중 변동). 이름과 기준 값의 이름을 함께 둔다. */
const KINDS: Record<string, { name: string; base: string }> = {
  [GAP_KIND.PLAN]: { name: '계획 대비', base: '계획' },
  [GAP_KIND.ESTIMATE]: { name: '추정 변경', base: '직전 승인본' },
}
export const kindOf = (code: string) => KINDS[code] ?? { name: code, base: '기준' }

/** 요약 지표: 살펴볼 칸이 몇이고, 그중 설명이 없는 칸이 몇이며, 무엇이 가장 큰지. */
function Overview({ gaps }: { gaps: Gap[] }) {
  const { orgName } = useSession()
  const [top] = gaps
  const [kind, comparison] = widest(top)
  const unexplained = gaps.filter((g) => g.reasons.length === 0).length
  return (
    <Stats>
      <Stat label="갭이 있는 칸" value={gaps.length} unit="칸" note={`계획 대비 ${gaps.filter((g) => g.plan).length}칸 · 추정 변경 ${gaps.filter((g) => g.estimate).length}칸`} />
      <Stat label="소명이 없는 칸" value={unexplained} unit="칸" tone={unexplained > 0 ? 'gap' : undefined} note={unexplained > 0 ? '조직이 아직 이유를 적지 않은 칸입니다.' : '모든 칸에 소명이 붙었습니다.'}>
        <Progress ratio={gaps.length > 0 ? unexplained / gaps.length : 0} tone="gap" />
      </Stat>
      <Stat label="가장 큰 차이" value={formatDelta(comparison.delta)} unit={top.unit} note={`${joinKept([orgName(top.organizationId), `${top.account} ${formatMonth(top.periodStart)}`])} ${keepTogether(`(${kindOf(kind).name} ${formatDeltaRate(comparison.rate)})`)}`} />
    </Stats>
  )
}

/** 한 비교의 칸: 차이를 크게, 그 아래에 증감률과 기준 값. */
function ComparisonCell({ kind, comparison, account }: { kind: string; comparison: Comparison | undefined; account: string }) {
  if (!comparison) return <TableCell className="num muted" data-label={kindOf(kind).name}>—</TableCell>
  return (
    <TableCell className="num" data-label={kindOf(kind).name}>
      <Delta value={comparison.delta} account={account} />
      <small>
        <span className="cmp-rate">{formatDeltaRate(comparison.rate)}</span>
        <span className="cmp-sep" aria-hidden="true"> · </span>
        <span className="cmp-base">{kindOf(kind).base} {formatAmount(comparison.baseline)}</span>
      </small>
    </TableCell>
  )
}

/** 열 너비(%). Astryx 표는 열을 똑같이 나누므로, 조직·계정과 비교 열에 자리를 더 준다. 비교 열은 보이는 수만큼 나눈다. */
const COLUMN_WIDTH = { label: 20, period: 10, current: 13, comparisons: 38, bar: 9, reason: 10 }

function GapTable({ gaps, selectedId, onSelect, kind }: { gaps: Gap[]; selectedId: string; onSelect: (id: string) => void; kind: string }) {
  const { orgName } = useSession()
  const units = [...new Set(gaps.map((g) => g.unit).filter(Boolean))]
  const unitHeader = units.length === 1 ? `(${units[0]})` : ''
  const max = Math.max(...gaps.map(sizeOf))
  const kinds = kind ? [kind] : [GAP_KIND.PLAN, GAP_KIND.ESTIMATE]
  return (
    <div className="gaps-wrap">
      <Table aria-label="갭 목록" className="gaps" density="compact" hasHover>
        <colgroup>
          <col style={{ width: `${COLUMN_WIDTH.label}%` }} />
          <col style={{ width: `${COLUMN_WIDTH.period}%` }} />
          <col style={{ width: `${COLUMN_WIDTH.current}%` }} />
          {kinds.map((k) => <col key={k} style={{ width: `${COLUMN_WIDTH.comparisons / kinds.length}%` }} />)}
          <col style={{ width: `${COLUMN_WIDTH.bar}%` }} />
          <col style={{ width: `${COLUMN_WIDTH.reason}%` }} />
        </colgroup>
        <TableHeader>
          <TableRow>
            <TableHeaderCell>조직 · 계정</TableHeaderCell>
            <TableHeaderCell>기간</TableHeaderCell>
            <TableHeaderCell className="num">이번 제출{unitHeader}</TableHeaderCell>
            {kinds.map((k) => <TableHeaderCell key={k} className="num">{kindOf(k).name}</TableHeaderCell>)}
            <TableHeaderCell>차이 폭</TableHeaderCell>
            <TableHeaderCell>소명</TableHeaderCell>
          </TableRow>
        </TableHeader>
        <TableBody>
          {gaps.map((gap) => (
            <TableRow key={gap.id} className={gap.id === selectedId ? 'picked' : undefined}>
              <TableHeaderCell scope="row" className="cell-btn"><button type="button" aria-pressed={gap.id === selectedId} aria-label={`${orgName(gap.organizationId)} · ${gap.account} ${formatMonth(gap.periodStart)}`} onClick={() => onSelect(gap.id)}>{orgName(gap.organizationId)} · {gap.account}</button></TableHeaderCell>
              <TableCell data-label="기간">{formatMonth(gap.periodStart)}</TableCell>
              <TableCell className="num strong" data-label="이번 제출">{gap.removed ? <span className="muted">없어진 줄</span> : formatAmount(gap.current)}</TableCell>
              {kinds.map((k) => <ComparisonCell key={k} kind={k} comparison={k === GAP_KIND.PLAN ? gap.plan : gap.estimate} account={gap.account} />)}
              <TableCell className="gap-bar-cell"><DeltaBar value={Number(widest(gap)[1].delta ?? 0)} max={max} polarity={accountPolarity(gap.account)} /></TableCell>
              <TableCell data-label="소명">{gap.reasons.length > 0 ? <span className="tag ok">소명 있음</span> : <span className="tag warn">소명 없음</span>}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <p className="hint muted" style={{ marginTop: 6 }}>차이가 큰 칸부터 · 금액 단위 {units.join(', ') || '—'}<span className="gap-bar-key"> · 막대 중앙이 0</span></p>
    </div>
  )
}

function GapDetail({ gap, reviewTo, back }: { gap: Gap; reviewTo: string | undefined; back: Back }) {
  const { orgName } = useSession()
  const [kind, comparison] = widest(gap)
  const valueKindText = gap.valueKind === 'ACTUAL' ? '실적' : gap.valueKind === 'PLAN' ? '계획' : '추정'
  const line = (code: string, found: Comparison | undefined) => (
    <div key={code} style={{ display: 'contents' }}>
      <dt>{kindOf(code).name}</dt>
      {found ? (
        <>
          <dd className="cmp-delta"><Delta value={found.delta} account={gap.account} /> <span className="muted">{formatDeltaRate(found.rate)}</span></dd>
          <dd className="path"><span>{kindOf(code).base} <b>{formatAmount(found.baseline)}</b></span><span className="path-to">→ 이번 제출 <b>{gap.removed ? '없음' : formatAmount(gap.current)}</b></span></dd>
        </>
      ) : (
        <dd className="cmp-delta muted">{kindOf(code).name} 갭 없음</dd>
      )}
    </div>
  )
  return (
    <section className="panel detail" aria-label="선택한 갭">
      <header>
        <p><span>{formatMonthLong(gap.periodStart)} {valueKindText}{gap.versionNo != null ? ` · v${gap.versionNo}` : ''}</span><span>원본 칸 {gap.address}</span></p>
        <h2>{orgName(gap.organizationId)} · {gap.account}</h2>
      </header>
      <div>
        <p className="figure"><Delta value={comparison.delta} account={gap.account} /><span className="unit">{gap.unit}</span><span className="rate">{formatDeltaRate(comparison.rate)}</span></p>
        <p>{kindOf(kind).name} 기준으로 가장 크게 벌어진 차이입니다.</p>
      </div>
      <div><dl className="compare">{line(GAP_KIND.PLAN, gap.plan)}{line(GAP_KIND.ESTIMATE, gap.estimate)}</dl></div>
      <div>
        <h3>소명</h3>
        {gap.reasons.length === 0 && <p className="muted">이 칸에 연결된 소명이 없습니다.</p>}
        {gap.reasons.map((view) => {
          const { original, planning } = splitRevisions(view)
          return (
            <blockquote key={view.reason.gap_reason_id}>
              <p>{original?.reason_revision_content}</p>
              {planning && <p className="muted">경영기획 정리본 · {planning.reason_revision_content}</p>}
            </blockquote>
          )
        })}
      </div>
      {reviewTo && <div>
        <Link className="btn primary" to={reviewTo} state={{ back }}><Icon name="check" size={15} />{gap.removed ? '버전 검토하기' : '이 칸 검토하기'}</Link>
        <p className="hint muted">{gap.removed ? '없어진 줄은 검토 화면의 갭 셀 목록에서 확인할 수 있습니다.' : '검토 화면이 이 칸을 고른 채로 열립니다.'}</p>
      </div>}
    </section>
  )
}

function Reasons({ reasons, gaps, submissions, month }: { reasons: ReasonView[]; gaps: Gap[]; submissions: Submission[]; month: string }) {
  const { orgName } = useSession()
  if (reasons.length === 0) return <p className="muted">{month ? '선택한 기준월에 소명이 없습니다.' : '이 회차에 쓴 소명이 없습니다.'}</p>
  const origin = (versionId: string) => {
    const submission = submissions.find((s) => s.versions.some((v) => v.document_version_id === versionId))
    const version = submission?.versions.find((v) => v.document_version_id === versionId)
    return submission && version ? `${orgName(submission.ledger.organization_id)} v${version.document_version_version_no}` : '—'
  }
  const linked = (view: ReasonView) => gaps.filter((g) => g.reasons.includes(view))
  return (
    <div className="table-wrap">
      <table className="data reason-table" aria-label="사유 모아 보기">
        <thead><tr><th>조직·버전</th><th>붙은 갭</th><th>조직 소명</th><th>경영기획 정리본</th><th scope="col">버전</th></tr></thead>
        <tbody>
          {reasons.map((view) => {
            const { original, planning } = splitRevisions(view)
            return (
              <tr key={view.reason.gap_reason_id}>
                <th scope="row">{origin(view.reason.document_version_id)}</th>
                <td data-label="붙은 갭">{linked(view).map((g) => <span key={g.id} style={{ display: 'block' }}>{g.account} {formatMonth(g.periodStart)} <Delta value={widest(g)[1].delta} account={g.account} /></span>)}{linked(view).length === 0 && <span className="muted">지금 조건에 없음</span>}</td>
                <td className="wrap" data-label="조직 소명">{original?.reason_revision_content}</td>
                <td className="wrap" data-label="경영기획 정리본">{planning?.reason_revision_content ?? <span className="muted">아직 없음</span>}</td>
                <td><Link className="btn" to={`/versions/${view.reason.document_version_id}/gaps`}>이 버전 열기</Link></td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

type Query = { organizationId: string; kind: string; basis: string; month: string }

function Filters({ query, onChange }: { query: Query; onChange: (next: Query) => void }) {
  const { organizations } = useSession()
  return (
    <div className="filters">
      <div className="seg" role="group" aria-label="비교 종류">
        {[['', '전체'], [GAP_KIND.PLAN, KINDS[GAP_KIND.PLAN].name], [GAP_KIND.ESTIMATE, KINDS[GAP_KIND.ESTIMATE].name]].map(([code, text]) => (
          <button key={code} type="button" aria-pressed={query.kind === code} onClick={() => onChange({ ...query, kind: code })}>{text}</button>
        ))}
      </div>
      <label className="grow">조직
        <select value={query.organizationId} onChange={(event) => onChange({ ...query, organizationId: event.target.value })}>
          <option value="">전체</option>
          {organizations.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.organization_name}</option>)}
        </select>
      </label>
      <label>기준월
        <input type="month" aria-label="기준월" value={query.month} onChange={(event) => onChange({ ...query, month: event.target.value })} />
      </label>
      {query.month && <button type="button" className="btn" onClick={() => onChange({ ...query, month: '' })}>전체 기간</button>}
      {query.basis !== '' && <button type="button" className="btn" onClick={() => onChange({ ...query, basis: '' })}>기본 비교로 돌아가기</button>}
    </div>
  )
}

/** 갭 분석(UI-12). 차이가 큰 칸부터 보고, 고른 칸의 기준·차이·사유를 한자리에서 읽는다. */
export function GapAnalysis() {
  const cycle = useCurrentCycle()
  return (
    <Page title="갭 분석" purpose="기준을 초과한 조직·계정별 차이(계획 대비 · 추정 변경)와 소명 현황을 한곳에서 비교하고 검토합니다.">
      {cycle ? <GapAnalysisWorkspace cycleId={cycle.collection_cycle_id} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

/** 조건과 고른 칸을 주소에 둔다. 검토 화면에 다녀와도 보던 목록과 칸이 그대로다. */
function useGapQuery() {
  const [params, setParams] = useSearchParams()
  const query: Query = {
    organizationId: params.get('org') ?? '', kind: params.get('kind') ?? '', basis: params.get('basis') ?? '',
    month: params.get('month') ?? '',
  }
  const update = (changes: Record<string, string>) => setParams((previous) => {
    const next = new URLSearchParams(previous)
    for (const [key, value] of Object.entries(changes)) (value ? next.set(key, value) : next.delete(key))
    return next
  }, { replace: true })
  const setQuery = (next: Query) => update({ org: next.organizationId, kind: next.kind, basis: next.basis, month: next.month, gap: '' })
  const setSelectedId = (id: string) => update({ gap: id })
  return { params, query, selectedId: params.get('gap') ?? '', setQuery, setSelectedId }
}

function GapAnalysisWorkspace({ cycleId }: { cycleId: string }) {
  const { params, query, selectedId, setQuery, setSelectedId } = useGapQuery()
  const overview = useAsync(() => api.gapAnalysis({
    collection_cycle_id: cycleId, organization_id: query.organizationId, period_month: query.month,
    comparison_kind: query.kind, comparison_basis: query.basis,
  }), [cycleId, query.organizationId, query.kind, query.basis, query.month])
  const reasons = useAsync(() => api.gapAnalysisReasons(cycleId, query.month), [cycleId, query.month])
  const submissions = useAsync(() => api.submissions(cycleId), [cycleId])
  return (
    <>
      <Filters query={query} onChange={setQuery} />
      {query.basis !== '' && <Banner tone="info">비교 기준은 조회용입니다. 갭 탐지와 Ping은 계획 대비·추정 변경 두 갭만 씁니다.</Banner>}
      <Async state={submissions}>
        {(entries) => <Async state={reasons}>{(notes) => (
          <Async state={overview}>
            {(data) => {
              const gaps = toGaps(data, notes, entries)
              const selected = gaps.find((g) => g.id === selectedId) ?? gaps[0]
              return (
                <>
                  {!selected ? (
                    <Empty title="조건에 맞는 갭이 없습니다">
                      {query.basis !== '' && <p>{BASES.find((b) => b.code === query.basis)?.text}로 견줄 과거 자료가 없습니다. 조회용 비교를 “쓰지 않음”으로 돌리면 계획 대비·추정 변경 갭이 보입니다.</p>}
                      {query.month && <button type="button" className="btn" onClick={() => setQuery({ ...query, month: '' })}>전체 기간 보기</button>}
                    </Empty>
                  ) : (
                    <>
                      <Overview gaps={gaps} />
                      <div className="gap-layout">
                        <GapTable gaps={gaps} selectedId={selected.id} onSelect={setSelectedId} kind={query.kind} />
                        <GapDetail key={selected.id} gap={selected} reviewTo={reviewPath(selected, entries)} back={{ to: `/gap-analysis?${params}`, label: '갭 분석으로 돌아가기' }} />
                      </div>
                    </>
                  )}
                  <section className="section">
                    <h2>사유 모아 보기</h2>
                    <Reasons reasons={notes} gaps={gaps} submissions={entries} month={query.month} />
                  </section>
                </>
              )
            }}
          </Async>
        )}</Async>}
      </Async>
    </>
  )
}
