import { useState } from 'react'
import { Table, TableBody, TableCell, TableHeader, TableHeaderCell, TableRow } from '@astryxdesign/core/Table'
import { Link, useSearchParams } from 'react-router'
import { api } from '../api/endpoints'
import type { ReasonView, Submission } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useCurrentCycle, useSession } from '../app/session'
import { FilterCard, TableCard } from '../components/cards'
import { Icon } from '../components/Icon'
import { Async, Banner, Delta, Empty, Page, SortHeader, TermTooltip, UnderlineTabs, type SortDirection } from '../components/ui'
import { DeltaBar, Stat, Stats } from '../components/viz'
import { GAP_KIND, VALUE_TYPE } from '../domain/codes'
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
    <div className="gap-overview">
      <Stats>
        <Stat tone="brand" label="가장 큰 차이" value={formatDelta(comparison.delta)} unit={top.unit} note={`${joinKept([orgName(top.organizationId), `${top.account} ${formatMonth(top.periodStart)}`])} ${keepTogether(`(${kindOf(kind).name} ${formatDeltaRate(comparison.rate)})`)}`} />
        <Stat label="갭이 있는 칸" value={gaps.length} unit="칸" note={`계획 대비 ${gaps.filter((g) => g.plan).length}칸 · 추정 변경 ${gaps.filter((g) => g.estimate).length}칸`} />
        <Stat label="소명이 없는 칸" value={unexplained} unit="칸" tone={unexplained > 0 ? 'gap' : undefined} />
      </Stats>
    </div>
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

type GapSortKey = 'account' | 'period' | 'current'
type GapSort = { key: GapSortKey; dir: Exclude<SortDirection, null> } | null

function sortGaps(gaps: Gap[], sort: GapSort): Gap[] {
  if (!sort) return gaps
  const factor = sort.dir === 'asc' ? 1 : -1
  const num = (value: string | null | undefined) => (value == null ? Number.NEGATIVE_INFINITY : Number(value))
  return gaps.toSorted((a, b) => {
    if (sort.key === 'account') return a.account.localeCompare(b.account, 'ko') * factor
    if (sort.key === 'period') return (a.periodStart ?? '').localeCompare(b.periodStart ?? '') * factor
    return (num(a.current) - num(b.current)) * factor
  })
}

const nextSort = (current: GapSort, key: GapSortKey): GapSort => {
  if (current?.key !== key) return { key, dir: 'asc' }
  return current.dir === 'asc' ? { key, dir: 'desc' } : null
}

/** 열 너비(%). 1열(계정·조직)·제출 금액·비교·소명 배지가 1440px 좌측 65% 폭 안에서 잘리지 않도록 배분한다(G1-H01). */
const COLUMN_WIDTH = { label: 23, period: 12, current: 17, comparisons: 36, reason: 12 }

function GapTable({ gaps, selectedId, onSelect, kind }: { gaps: Gap[]; selectedId: string; onSelect: (id: string) => void; kind: string }) {
  const { orgName } = useSession()
  const [sort, setSort] = useState<GapSort>(null)
  const units = [...new Set(gaps.map((g) => g.unit).filter(Boolean))]
  const unitHeader = units.length === 1 ? `(${units[0]})` : ''
  const max = Math.max(...gaps.map(sizeOf))
  const kinds = kind ? [kind] : [GAP_KIND.PLAN, GAP_KIND.ESTIMATE]
  const ordered = sortGaps(gaps, sort)
  const groups = new Map<Gap['organizationId'], Gap[]>()
  for (const gap of ordered) {
    const organization = groups.get(gap.organizationId)
    if (organization) organization.push(gap)
    else groups.set(gap.organizationId, [gap])
  }
  const dirOf = (key: GapSortKey): SortDirection => (sort?.key === key ? sort.dir : null)
  return (
    <TableCard title="갭 목록" className="gap-list-card" caption={<>조직별 갭 · 금액 단위 {units.join(', ') || '—'}<span className="gap-bar-key"> · 막대 중앙이 0</span></>}>
    <div className="gaps-wrap">
      <Table aria-label="갭 목록" className="gaps" density="compact" hasHover>
        <colgroup>
          <col style={{ width: `${COLUMN_WIDTH.label}%` }} />
          <col style={{ width: `${COLUMN_WIDTH.period}%` }} />
          <col style={{ width: `${COLUMN_WIDTH.current}%` }} />
          {kinds.map((k) => <col key={k} style={{ width: `${COLUMN_WIDTH.comparisons / kinds.length}%` }} />)}
          <col style={{ width: `${COLUMN_WIDTH.reason}%` }} />
        </colgroup>
        <TableHeader>
          <TableRow>
            <SortHeader label="계정 · 칸" direction={dirOf('account')} onToggle={() => setSort((s) => nextSort(s, 'account'))} />
            <SortHeader label="기간" direction={dirOf('period')} onToggle={() => setSort((s) => nextSort(s, 'period'))} />
            <SortHeader label={`이번 제출${unitHeader}`} align="right" direction={dirOf('current')} onToggle={() => setSort((s) => nextSort(s, 'current'))} />
            {kinds.map((k) => <TableHeaderCell key={k} className="num">{kindOf(k).name}</TableHeaderCell>)}
            <TableHeaderCell>소명</TableHeaderCell>
          </TableRow>
        </TableHeader>
        {[...groups.entries()].map(([id, entries]) => (
          <TableBody key={id} aria-label={id ? orgName(id) : '조직 미연결'}>
            <TableRow className="gap-organization-row">
              <th scope="rowgroup" colSpan={kinds.length + 4}>{id ? orgName(id) : '조직 미연결'} <small>{entries.length}칸</small></th>
            </TableRow>
            {entries.map((gap) => (
              <GapDataRow key={gap.id} gap={gap} kinds={kinds} selectedId={selectedId} max={max} onSelect={onSelect} />
            ))}
          </TableBody>
        ))}
      </Table>
    </div>
    </TableCard>
  )
}

function GapDataRow({ gap, kinds, selectedId, max, onSelect }: {
  gap: Gap; kinds: string[]; selectedId: string; max: number; onSelect: (id: string) => void
}) {
  const { orgName } = useSession()
  return (
    <TableRow className={gap.id === selectedId ? 'picked' : undefined}>
      <TableHeaderCell scope="row" className="cell-btn">
        <button type="button" aria-pressed={gap.id === selectedId} aria-label={`${orgName(gap.organizationId)} · ${gap.account} ${formatMonth(gap.periodStart)}`} onClick={() => onSelect(gap.id)}>
          <span className="gap-row-acct">{gap.account}</span>
          <span className="gap-row-org">{gap.address}</span>
        </button>
      </TableHeaderCell>
      <TableCell data-label="기간">{formatMonth(gap.periodStart)}</TableCell>
      <TableCell className="num strong" data-label="이번 제출">
        <span>{gap.removed ? <span className="muted">없어진 줄</span> : formatAmount(gap.current)}</span>
        <span className="gap-inline-bar"><DeltaBar value={Number(widest(gap)[1].delta ?? 0)} max={max} polarity={accountPolarity(gap.account)} /></span>
      </TableCell>
      {kinds.map((k) => <ComparisonCell key={k} kind={k} comparison={k === GAP_KIND.PLAN ? gap.plan : gap.estimate} account={gap.account} />)}
      <TableCell className="gap-reason-cell" data-label="소명">{gap.reasons.length > 0 ? <span className="tag ok">소명 있음</span> : <span className="tag warn">소명 없음</span>}</TableCell>
    </TableRow>
  )
}

function GapDetail({ gap, reviewTo, back }: { gap: Gap; reviewTo: string | undefined; back: Back }) {
  const { orgName } = useSession()
  const [kind, comparison] = widest(gap)
  const rawType = gap.valueType ?? gap.valueKind
  const valueKindText = rawType === VALUE_TYPE.ACTUAL ? '실적' : rawType === VALUE_TYPE.PLAN ? '계획' : '추정'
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
        <h3>소명 <TermTooltip term="소명" /></h3>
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

const BRIEF_LINKED_LIMIT = 3

function LinkedGapSummary({ items }: { items: Gap[] }) {
  const [expanded, setExpanded] = useState(false)
  if (items.length === 0) return <span className="muted">지금 조건에 없음</span>
  const visible = expanded ? items : items.slice(0, BRIEF_LINKED_LIMIT)
  const hiddenCount = items.length - BRIEF_LINKED_LIMIT
  return (
    <div className="reason-linked">
      {visible.map((g) => (
        <span key={g.id} className="reason-linked-item">
          {g.account} {formatMonth(g.periodStart)} <Delta value={widest(g)[1].delta} account={g.account} />
        </span>
      ))}
      {hiddenCount > 0 && (
        <button type="button" className="btn quiet reason-more-btn" onClick={() => setExpanded((v) => !v)}>
          {expanded ? '접기' : `외 ${hiddenCount}건 더 보기`}
        </button>
      )}
    </div>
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
    <div className="table-wrap reason-table-wrap">
      <table className="data reason-table" aria-label="사유 모아 보기">
        <thead><tr><th>조직·버전</th><th>붙은 갭</th><th>조직 소명</th><th>경영기획 정리본</th><th scope="col">버전</th></tr></thead>
        <tbody>
          {reasons.map((view) => {
            const { original, planning } = splitRevisions(view)
            return (
              <tr key={view.reason.gap_reason_id}>
                <th scope="row">{origin(view.reason.document_version_id)}</th>
                <td data-label="붙은 갭"><LinkedGapSummary items={linked(view)} /></td>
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

function yearMonthOptions(planningYear: number, selected: string): string[] {
  const base = Array.from({ length: 12 }, (_, index) => `${planningYear}-${String(index + 1).padStart(2, '0')}`)
  if (selected && !base.includes(selected)) return [...base, selected].sort()
  return base
}

function Filters({ query, planningYear, onChange }: { query: Query; planningYear: number; onChange: (next: Query) => void }) {
  const { organizations } = useSession()
  const months = yearMonthOptions(planningYear, query.month)
  return (
    <FilterCard label="갭 조건">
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
        <select aria-label="기준월" value={query.month} onChange={(event) => onChange({ ...query, month: event.target.value })}>
          <option value="">전체 월</option>
          {months.map((m) => <option key={m} value={m}>{formatMonthLong(m)}</option>)}
        </select>
      </label>
      {query.month && <button type="button" className="btn" onClick={() => onChange({ ...query, month: '' })}>전체 기간</button>}
      {query.basis !== '' && <button type="button" className="btn" onClick={() => onChange({ ...query, basis: '' })}>기본 비교로 돌아가기</button>}
    </FilterCard>
  )
}

/** 갭 분석(UI-12). 차이가 큰 칸부터 보고, 고른 칸의 기준·차이·사유를 한자리에서 읽는다. */
export function GapAnalysis() {
  const cycle = useCurrentCycle()
  return (
    <Page title="갭 분석" context={cycle && <b>{formatMonthLong(cycle.collection_cycle_collection_month)} 회차</b>}>
      {cycle ? <GapAnalysisWorkspace cycleId={cycle.collection_cycle_id} planningYear={cycle.collection_cycle_planning_year} /> : <Empty title="등록된 회차가 없습니다" />}
    </Page>
  )
}

/** 사유 모아 보기가 길어 갭 목록 아래로 한참 내려가야 했다. 별도 탭으로 나눈다(12/4 요청). */
const GAPS_VIEW = 'gaps'
const REASONS_VIEW = 'reasons'
type GapView = typeof GAPS_VIEW | typeof REASONS_VIEW

function ViewTabs({ view, gapCount, reasonCount, onChange }: { view: GapView; gapCount: number; reasonCount: number; onChange: (view: GapView) => void }) {
  return (
    <UnderlineTabs label="갭 분석 보기" items={[
      { key: GAPS_VIEW, label: '갭 목록', count: gapCount, active: view === GAPS_VIEW, onClick: () => onChange(GAPS_VIEW) },
      { key: REASONS_VIEW, label: '사유 모아 보기', count: reasonCount, active: view === REASONS_VIEW, onClick: () => onChange(REASONS_VIEW) },
    ]} />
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
  const view: GapView = params.get('view') === REASONS_VIEW ? REASONS_VIEW : GAPS_VIEW
  const setView = (next: GapView) => update({ view: next === REASONS_VIEW ? REASONS_VIEW : '' })
  return { params, query, selectedId: params.get('gap') ?? '', setQuery, setSelectedId, view, setView }
}

function GapAnalysisWorkspace({ cycleId, planningYear }: { cycleId: string; planningYear: number }) {
  const { params, query, selectedId, setQuery, setSelectedId, view, setView } = useGapQuery()
  const overview = useAsync(() => api.gapAnalysis({
    collection_cycle_id: cycleId, organization_id: query.organizationId, period_month: query.month,
    comparison_kind: query.kind, comparison_basis: query.basis,
  }), [cycleId, query.organizationId, query.kind, query.basis, query.month])
  const reasons = useAsync(() => api.gapAnalysisReasons(cycleId, query.month), [cycleId, query.month])
  const submissions = useAsync(() => api.submissions(cycleId), [cycleId])
  return (
    <>
      <Filters query={query} planningYear={planningYear} onChange={setQuery} />
      {query.basis !== '' && <Banner tone="info">비교 기준은 조회용입니다. 갭 탐지와 Ping은 계획 대비·추정 변경 두 갭만 씁니다.</Banner>}
      <Async state={submissions}>
        {(entries) => <Async state={reasons}>{(notes) => (
          <Async state={overview}>
            {(data) => {
              const gaps = toGaps(data, notes, entries)
              const selected = gaps.find((g) => g.id === selectedId) ?? gaps[0]
              const reasonsView = (
                <TableCard title="사유 모아 보기" caption="조직 소명과 경영기획 정리본을 버전별로 모았습니다.">
                  <Reasons reasons={notes} gaps={gaps} submissions={entries} month={query.month} />
                </TableCard>
              )
              return (
                <>
                  <ViewTabs view={view} gapCount={gaps.length} reasonCount={notes.length} onChange={setView} />
                  {view === REASONS_VIEW ? reasonsView : !selected ? (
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
                </>
              )
            }}
          </Async>
        )}</Async>}
      </Async>
    </>
  )
}
