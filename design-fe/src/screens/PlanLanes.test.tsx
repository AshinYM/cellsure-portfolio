import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { installMockServer } from '../api/mock/server'
import { renderApp } from '../test/app'

afterEach(() => vi.restoreAllMocks())

test('갭 분석은 부제와 금액 단위 머리글을 보이고 미정 조회용 비교 드롭다운을 숨긴다', async () => {
  renderApp('/gap-analysis')
  const table = await screen.findByRole('table', { name: '갭 목록' })

  expect(screen.getByRole('heading', { level: 1, name: '갭 분석' }).parentElement?.textContent).toContain('기준을 초과한')
  expect(within(table).getByRole('columnheader', { name: /이번 제출.*천원/ })).toBeTruthy()
  expect(screen.queryByLabelText('조회용 비교')).toBeNull()
  expect(screen.getByLabelText('기준월').getAttribute('aria-label')).toBe('기준월')
})

test('전사 집계는 승인 조직이 1곳뿐일 때 구성 막대를 접고 1/N곳 문구 모순을 없애며 내보내기 범위를 단추 옆에 둔다', async () => {
  const server = installMockServer()
  const originalAgg = api.aggregates
  vi.spyOn(api, 'aggregates').mockImplementation(async (cycleId) => {
    const agg = await originalAgg(cycleId)
    // ORG-C(idx=2)는 최신 승인본이 반영된 조직이라 stale=0, 반영 1/4곳 상태를 만든다.
    return {
      ...agg,
      used_versions: agg.used_versions.map((u, idx) => (idx === 2 ? u : { ...u, version: null, review_event: null })),
      organization_values: agg.organization_values?.map((v) => ({ ...v, approved_amount: '530137' })),
    }
  })
  vi.spyOn(api, 'adjustments').mockResolvedValue([])
  try {
    renderApp('/aggregates', 'u-p1', server)
    await screen.findByRole('rowheader', { name: 'ORG-A · 첨부1 · 2026' })

    expect(screen.getByText(/선택 원장 승인본.*Contingency 제외/)).toBeTruthy()
    expect(screen.getByText(/반영된 원장 1건은 최신 승인본/)).toBeTruthy()
    expect(screen.queryByText(/모든 원장이 최신 승인본으로 집계됐습니다/)).toBeNull()
    expect(screen.getByText(/등록된 Contingency 조정이 없습니다/)).toBeTruthy()
    const detail = screen.getByRole('button', { name: '전사 월별 상세' })
    expect(detail.getAttribute('aria-expanded')).toBe('false')
    expect(screen.queryByText('월별 조직 구성')).toBeNull()
    expect(screen.getByLabelText('월').getAttribute('aria-label')).toBe('월')
    expect(screen.getByLabelText('금액(천원)').getAttribute('aria-label')).toBe('금액(천원)')
    expect(screen.getByLabelText('근거').getAttribute('aria-label')).toBe('근거')
  } finally {
    vi.restoreAllMocks()
  }
})

test('전사 집계 월별 구성 막대 툴팁 숫자는 천 단위 쉼표를 적용한다', async () => {
  const server = installMockServer()
  const originalAgg = api.aggregates
  vi.spyOn(api, 'aggregates').mockImplementation(async (cycleId) => {
    const agg = await originalAgg(cycleId)
    return {
      ...agg,
      organization_values: agg.organization_values?.map((v) => ({ ...v, approved_amount: '530137' })),
    }
  })
  renderApp('/aggregates', 'u-p1', server)
  await screen.findByRole('rowheader', { name: 'ORG-A · 첨부1 · 2026' })

  fireEvent.click(screen.getByRole('button', { name: '전사 월별 상세' }))
  const tooltip = document.querySelector('.composition-chart rect title')
  expect(tooltip?.textContent).toContain('530,137')
  expect(tooltip?.textContent).not.toContain('530137')
})

test('전사 집계는 회차 계획 연도와 누계 기간의 실적만 합산한다', async () => {
  const originalAgg = api.aggregates
  vi.spyOn(api, 'aggregates').mockImplementation(async (cycleId) => ({
    ...(await originalAgg(cycleId)),
    values: [
      ...['2025-01', '2026-02', '2026-09'].map((month) => ({ period_month: month, value_type: 'ACTUAL' })),
      ...['2026-10', '2026-12'].map((month) => ({ period_month: month, value_type: 'ESTIMATE' })),
    ].map((value) => ({ ...value, account_key: 'BWA', approved_amount: '100', adjustment_amount: null, total_amount: '100' })),
  }))
  renderApp('/aggregates')

  const summary = within(await screen.findByRole('table', { name: '전사 누계' }))
  const row = (label: string) => within(summary.getByRole('rowheader', { name: label }).closest('tr')!)
  expect(row('계정별 승인 실적').getByText('200')).toBeTruthy()
  expect(row('계정별 승인 추정').getByText('100')).toBeTruthy()
})

test('시나리오는 빈 목록에서 두 개 저장해야 비교할 수 있다고 안내하고 이름 칸에 접근 가능한 이름을 둔다', async () => {
  const server = installMockServer()
  server.db.scenarios = []
  renderApp('/scenarios', 'u-p1', server)

  expect(await screen.findByText(/두 개 이상 저장하면/)).toBeTruthy()
  expect(screen.getByLabelText('시나리오 이름').getAttribute('aria-label')).toBe('시나리오 이름')
})

test('설정은 전사 설정임을 제목·부제로 밝히고 Ping 저장 단추도 변경이 있을 때만 활성화하며 빈 변경 이력을 안내한다', async () => {
  const server = installMockServer()
  const originalPing = api.pingSettings
  vi.spyOn(api, 'pingSettings').mockImplementation(async (cycleId) => ({
    ...(await originalPing(cycleId)),
    audit_events: [],
  }))
  renderApp('/settings', 'u-p1', server)

  const heading = await screen.findByRole('heading', { level: 1 })
  expect(heading.textContent).toContain('전사')
  expect(heading.parentElement?.textContent).toContain('전사')
  const pingSave = (await screen.findByRole('button', { name: 'Ping 설정 저장' })) as HTMLButtonElement
  expect(pingSave.disabled).toBe(true)
  expect(screen.getByText('아직 변경 이력이 없습니다.')).toBeTruthy()
  expect(screen.getByLabelText('다음 회차부터 — 증감률(%)').getAttribute('aria-label')).toBe('다음 회차부터 — 증감률(%)')
  expect(screen.getByLabelText('다음 회차부터 — 금액(천원)').getAttribute('aria-label')).toBe('다음 회차부터 — 금액(천원)')

  fireEvent.click(screen.getByLabelText('담당자B2 Ping 수신'))
  expect(pingSave.disabled).toBe(false)
})

test('사용자 관리는 기본 선택, 검색·역할 필터, 활성 배지를 제공한다', async () => {
  renderApp('/users')
  await screen.findByRole('button', { name: '신규 사용자1' })

  // 이름을 누르기 전에는 권한 지정 상자가 열려 있지 않다.
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.getByLabelText('사용자 검색')).toBeTruthy()

  const filterGroup = screen.getByRole('group', { name: '역할 필터' })
  fireEvent.click(within(filterGroup).getByRole('button', { name: /경영기획/ }))
  await waitFor(() => expect(screen.queryByRole('button', { name: '신규 사용자1' })).toBeNull())

  fireEvent.click(within(filterGroup).getByRole('button', { name: /전체/ }))
  fireEvent.change(screen.getByLabelText('사용자 검색'), { target: { value: '담당자A1' } })
  expect(screen.getByRole('button', { name: '담당자A1' })).toBeTruthy()
  expect(screen.queryByRole('button', { name: '신규 사용자1' })).toBeNull()
})

test('검증 결과는 개발 내부 코드·클래스명을 현업 표현으로 바꾸고 분자·분모에 쉼표를 적용한다', async () => {
  const server = installMockServer()
  server.db.metrics = [
    {
      dataset_id: 'S03_첨부2',
      mlflow_run_id: null,
      metric_name: 'recognition_rate',
      template_id: null,
      document_version_id: null,
      numerator: 15210,
      denominator: 15210,
      ratio: null,
      measured_at: '2026-11-23T00:00:00+09:00',
      status: 'unmeasured',
      note: 'D-08 공식 인식률 분모 기준은 첨부1(OpEx·매출) 전용이라 unmeasured로 둠. 참고: BE Attachment2Reader 후보 칸 기준 15,210/15,210칸(경고 0건) 전부 인식',
    },
  ]
  renderApp('/validation', 'u-p1', server)

  expect(await screen.findByRole('heading', { name: /첨부2/ })).toBeTruthy()
  expect(screen.queryByText('S03_첨부2')).toBeNull()
  expect(screen.queryByText(/Attachment2Reader|D-08|unmeasured/)).toBeNull()
  expect(screen.getAllByText('15,210').length).toBeGreaterThanOrEqual(2)
})

test('갭 분석은 실적 갭을 실적으로 표시하고, 기준월 드롭다운·열 정렬·소명 툴팁·사유 접기를 제공한다', async () => {
  const server = installMockServer()
  const originalGap = api.gapAnalysis
  const originalReasons = api.gapAnalysisReasons
  vi.spyOn(api, 'gapAnalysis').mockImplementation(async (params) => {
    const data = await originalGap(params)
    return {
      ...data,
      cells: data.cells.map((c) => ({ ...c, cell_value_value_kind: 'AMOUNT', cell_value_value_type: 'ACTUAL' })),
    }
  })
  vi.spyOn(api, 'gapAnalysisReasons').mockImplementation(async (cycleId, month) => {
    const [first] = await originalReasons(cycleId, month)
    const ov = await originalGap({ collection_cycle_id: cycleId })
    const allGapIds = ov.gaps.filter((g) => g.gap_cell_exceeds_threshold).map((g) => g.gap_cell_id)
    if (!first) return []
    return [{
      ...first,
      links: allGapIds.map((gap_cell_id, i) => ({ reason_gap_id: `rg-many-${i}`, reason_revision_id: first.revisions[0].reason_revision_id, gap_cell_id })),
    }]
  })
  renderApp('/gap-analysis', 'u-p1', server)

  const table = await screen.findByRole('table', { name: '갭 목록' })
  // 1열은 계정명·조직명으로 분리되어 잘림을 막는다(G1-H01).
  expect(table.querySelector('.gap-row-acct')).not.toBeNull()
  expect(table.querySelector('.gap-row-org')).not.toBeNull()
  // 기준월은 브라우저 빈 포맷(----년 ---)을 노출하지 않는 select다(G1-M07).
  expect(screen.getByLabelText('기준월').tagName).toBe('SELECT')
  // 상세 헤더는 cell_value_value_type=ACTUAL을 실적으로 표시한다(G1-M01).
  const detail = screen.getByRole('region', { name: '선택한 갭' })
  expect(detail.textContent).toContain('실적')
  expect(detail.textContent).not.toMatch(/2026년 \d+월 추정/)
  // 사유 모아 보기에서 연결 갭이 4건 이상이면 3건만 보이고 더 보기 단추로 펼친다(G1-M01).
  const reasonTable = screen.getByRole('table', { name: '사유 모아 보기' })
  const moreBtn = within(reasonTable).getByRole('button', { name: /외 \d+건 더 보기/ })
  fireEvent.click(moreBtn)
  expect(within(reasonTable).getByRole('button', { name: '접기' })).toBeTruthy()
  // 공용 SortHeader·TermTooltip 연결(G1-M06).
  const periodHeader = within(table).getByRole('columnheader', { name: '기간' })
  expect(periodHeader.getAttribute('aria-sort')).toBe('none')
  fireEvent.click(within(periodHeader).getByRole('button', { name: '기간' }))
  expect(periodHeader.getAttribute('aria-sort')).toBe('ascending')
  expect(screen.getByRole('button', { name: '소명 설명 보기' })).toBeTruthy()
})

test('전사 집계는 Contingency 관리와 연결 합산의 월 상세·연도 선택을 제공한다', async () => {
  const server = installMockServer()
  const originalCons = api.consolidated
  vi.spyOn(api, 'consolidated').mockImplementation(async (cycleId) => {
    const base = await originalCons(cycleId)
    const months2026 = Array.from({ length: 12 }, (_, i) => `2026-${String(i + 1).padStart(2, '0')}`)
    return {
      ...base,
      values: [
        { period_month: '2025-12', account_key: '외주용역비', value_type: 'ESTIMATE', separate_amount: '100', subsidiary_amount: null, consolidated_amount: '100' },
        ...months2026.map((m) => ({ period_month: m, account_key: '외주용역비', value_type: 'ESTIMATE', separate_amount: '15079312', subsidiary_amount: null, consolidated_amount: '15079312' })),
      ],
    }
  })
  renderApp('/aggregates', 'u-p1', server)
  await screen.findByRole('rowheader', { name: 'ORG-A · 첨부1 · 2026' })

  // Contingency 월 선택은 select(G1-M07), 툴팁 연결(G1-M06)
  expect(screen.getByLabelText('월').tagName).toBe('SELECT')
  expect(screen.getByRole('button', { name: 'Contingency 설명 보기' })).toBeTruthy()
  // Contingency 표는 상태 머리글을 가진다(G1-H02)
  const contTable = screen.getByRole('table', { name: 'Contingency 항목' })
  expect(within(contTable).getByRole('columnheader', { name: '상태' })).toBeTruthy()
  const consYear = screen.getByRole('combobox', { name: '연결 조회 연도' })
  expect(consYear).toHaveProperty('value', '2026')
  fireEvent.click(screen.getByRole('button', { name: '연간 합계' }))
  fireEvent.click(screen.getByRole('button', { name: '연결 월별 상세' }))
  const consTable = within(screen.getByRole('table', { name: '연결 월별 금액' }))
  expect(consTable.getByRole('rowheader', { name: '12월' })).toBeTruthy()
  fireEvent.change(consYear, { target: { value: '2025' } })
  const december = within(consTable.getByRole('rowheader', { name: '12월' }).closest('tr')!)
  expect(december.getAllByText('100')).toHaveLength(2)
})

test('설정과 사용자 관리는 공용 TermTooltip과 SortHeader를 연결한다', async () => {
  renderApp('/settings')
  expect(await screen.findByRole('button', { name: '갭 설명 보기' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Ping 설명 보기' })).toBeTruthy()

  renderApp('/users')
  await screen.findByRole('button', { name: '신규 사용자1' })
  const nameHeader = screen.getByRole('columnheader', { name: '표시명' })
  expect(nameHeader.getAttribute('aria-sort')).toBe('none')
  fireEvent.click(within(nameHeader).getByRole('button', { name: '표시명' }))
  expect(nameHeader.getAttribute('aria-sort')).toBe('ascending')
})

test('연결 합산은 누계를 먼저 보이고 펼친 상세에서 같은 월 범위를 읽는다', async () => {
  renderApp('/aggregates')
  const summary = within(await screen.findByRole('table', { name: '연결 합산 누계' }))
  const row = within(summary.getByRole('rowheader', { name: '연결 합산 (내부거래 소거 전)' }).closest('tr')!)
  expect(row.getByText('1,360')).toBeTruthy()
  expect(screen.queryByRole('table', { name: '연결 월별 금액' })).toBeNull()

  fireEvent.click(screen.getByRole('button', { name: '연결 월별 상세' }))
  const detail = within(screen.getByRole('table', { name: '연결 월별 금액' }))
  expect(detail.getByRole('rowheader', { name: '11월' })).toBeTruthy()
  expect(detail.queryByRole('rowheader', { name: '12월' })).toBeNull()
})
