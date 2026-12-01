import { cleanup, fireEvent, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../api/endpoints'
import { renderApp } from '../test/app'

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

test('경영기획은 CellSure 주 메뉴에서 인사이트를 열고 상단에서 리포트를 바꾼다', async () => {
  renderApp('/home')
  fireEvent.click(await screen.findByRole('link', { name: '인사이트' }))
  const menu = await screen.findByRole('navigation', { name: '인사이트 메뉴' })
  expect(within(menu).getByRole('link', { name: '전사 월간 리포트' }).getAttribute('aria-current')).toBe('page')
  expect(screen.getByTestId('location').textContent).toBe('/insights')
  expect(screen.getByText('합성 데이터 · 2026년 10월')).toBeTruthy()
  fireEvent.click(within(menu).getByRole('link', { name: '차년도 계획 제언' }))
  expect(screen.getByTestId('location').textContent).toBe('/insights?view=annual')
  expect(await screen.findByRole('heading', { name: '정상화 경상 실적 산출 과정' })).toBeTruthy()
})

test('조직 담당자의 주 메뉴와 직접 주소에서 인사이트 전사 수치를 숨긴다', async () => {
  renderApp('/insights', 'u-a1')
  expect(await screen.findByRole('heading', { name: '볼 수 없는 화면입니다' })).toBeTruthy()
  expect(screen.queryByRole('link', { name: '인사이트' })).toBeNull()
  expect(screen.queryByText('합성 데이터 · 2026년 10월')).toBeNull()
})

test('월간 추세의 미집계 월을 고르고 보정 계획과 차이를 읽는다', async () => {
  renderApp('/insights?view=typo')
  fireEvent.click(await screen.findByRole('button', { name: '2026년 5월 실적 미집계' }))
  expect(within(screen.getByRole('region', { name: '선택한 월 상세' })).getByText('미집계')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '영업이익 변동 요인' }))
  fireEvent.click(screen.getByRole('button', { name: '영업일수 보정' }))
  const detail = screen.getByRole('region', { name: '선택한 요인 상세' })
  expect(within(detail).getByText('8,040,000')).toBeTruthy()
  expect(within(detail).getByText('−1,060,000')).toBeTruthy()
})

test('소명 검증은 금액이 표시되는 경우에만 원문과 이력에 단위를 표시한다', async () => {
  renderApp('/insights?view=audit')
  await screen.findByRole('region', { name: '현업 제출 소명 원문' })
  const prose = () => within(screen.getByRole('region', { name: '현업 제출 소명 원문' }))
  const history = () => within(screen.getByRole('region', { name: '최근 12개월 소명 이력' }))
  expect(prose().getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '논리 결함 · 미승인' }))
  expect(prose().queryByText('단위: 천원')).toBeNull()
  expect(history().getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '정상 일치' }))
  expect(history().queryByText('단위: 천원')).toBeNull()
})

test('대화형 QnA는 기존 Agent 질문 API를 사용한다', async () => {
  const create = vi.spyOn(api, 'createAgentRun')
  renderApp('/insights?view=qna')
  const question = await screen.findByRole('textbox', { name: '질문' })
  fireEvent.change(question, { target: { value: '4월 지급수수료 계획 대비 갭은?' } })
  fireEvent.click(screen.getByRole('button', { name: '질문 보내기' }))
  expect(create).toHaveBeenCalledWith({ agent_run_kind: 'ASK', message: '4월 지급수수료 계획 대비 갭은?' })
  expect(screen.queryByText('합성 데이터 · 2026년 10월')).toBeNull()
})

test('변동 원인 범위를 선택한 뒤 해당 조직의 소명 근거를 확인한다', async () => {
  renderApp('/insights')
  const causes = await screen.findByRole('region', { name: '변동 원인과 영향 조직' })
  fireEvent.click(within(causes).getByRole('button', { name: '국소 원인' }))
  expect(within(causes).queryByRole('button', { name: '원자재 국제시세 상승' })).toBeNull()
  fireEvent.click(within(causes).getByRole('button', { name: '마케팅 집행 이연' }))
  expect(within(causes).getByText('근거 DOC-125 외 1건')).toBeTruthy()
})

test('차년도 추세에 금액이 없을 때도 정규화 산출 영역에는 금액 단위를 표시한다', async () => {
  renderApp('/insights?view=annual')
  const forecast = await screen.findByRole('region', { name: '과거 실적과 차년도 제출 계획' })
  expect(within(forecast).queryByText('단위: 천원')).toBeNull()
  const normalization = screen.getByRole('region', { name: '정상화 경상 실적 산출 과정' })
  expect(within(normalization).getByText('단위: 천원')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: '원자재 단가 연동 누락' }))
  expect(screen.getByRole('heading', { name: '분기 원재료 단가 범위 반영 검토' })).toBeTruthy()
})
