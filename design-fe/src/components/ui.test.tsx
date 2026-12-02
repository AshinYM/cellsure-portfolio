import { act, fireEvent, render, screen } from '@testing-library/react'
import { StrictMode } from 'react'
import { MemoryRouter } from 'react-router'
import { expect, test, vi } from 'vitest'
import { Delta, Dialog, Empty, ErrorBoundary, SortHeader, TERM_DEFINITIONS, TermTooltip, ToastProvider, UnderlineTabs, useToast } from './ui'

function Broken(): never {
  throw new Error('그리다 실패')
}

test('화면을 그리다 난 오류는 그 화면 안에 가두고, 주소가 바뀌면 다시 그린다', () => {
  const silenced = vi.spyOn(console, 'error').mockImplementation(() => {})
  try {
    const { rerender } = render(<ErrorBoundary resetKey="/a"><Broken /></ErrorBoundary>)
    expect(screen.getByRole('alert').textContent).toContain('화면을 그리지 못했습니다')

    rerender(<ErrorBoundary resetKey="/b"><p>다른 화면</p></ErrorBoundary>)
    expect(screen.getByText('다른 화면')).toBeTruthy()
  } finally {
    silenced.mockRestore()
  }
})

test('확인 상자는 열려 있는 동안 온 닫힘 신호를 무시한다(개발 모드에서 열자마자 닫히지 않는다)', () => {
  const onClose = vi.fn()
  render(<StrictMode><Dialog title="확인" onClose={onClose} actions={null}>내용</Dialog></StrictMode>)
  const dialog = screen.getByRole('dialog', { hidden: true }) as HTMLDialogElement

  // 개발 모드는 효과를 한 번 더 돌린다. 첫 정리에서 닫으며 생긴 close 이벤트가 다시 연 뒤에 도착한다.
  dialog.setAttribute('open', '')
  fireEvent(dialog, new Event('close'))
  expect(onClose).not.toHaveBeenCalled()

  dialog.removeAttribute('open')
  fireEvent(dialog, new Event('close'))
  expect(onClose).toHaveBeenCalledTimes(1)
})

test('확인 상자는 헤더 우상단에 닫기(×) 단추를 두고 누르면 닫힌다', () => {
  const onClose = vi.fn()
  render(<Dialog title="승인 확인" onClose={onClose} actions={null}>내용</Dialog>)
  const closeButton = screen.getByRole('button', { name: '승인 확인 닫기', hidden: true })
  fireEvent.click(closeButton)
  expect(onClose).toHaveBeenCalledTimes(1)
})

test('토스트는 최대 3건까지 대기열로 쌓고 개별 닫기와 호버 일시정지를 지원한다', () => {
  vi.useFakeTimers()
  try {
    function Trigger() {
      const toast = useToast()
      return (
        <div>
          <button type="button" onClick={() => toast('첫 번째')}>1</button>
          <button type="button" onClick={() => toast('두 번째')}>2</button>
          <button type="button" onClick={() => toast('세 번째')}>3</button>
          <button type="button" onClick={() => toast('네 번째')}>4</button>
        </div>
      )
    }
    render(<ToastProvider><Trigger /></ToastProvider>)

    fireEvent.click(screen.getByRole('button', { name: '1' }))
    fireEvent.click(screen.getByRole('button', { name: '2' }))
    fireEvent.click(screen.getByRole('button', { name: '3' }))
    fireEvent.click(screen.getByRole('button', { name: '4' }))

    // 최대 3건 유지: 첫 번째는 밀려나고 2~4번째만 남는다.
    expect(screen.queryByText('첫 번째')).toBeNull()
    expect(screen.getByText('두 번째')).toBeTruthy()
    expect(screen.getByText('세 번째')).toBeTruthy()
    expect(screen.getByText('네 번째')).toBeTruthy()

    // 호버 중에는 자동 닫힘 타이머가 멈춘다.
    const item = screen.getByText('두 번째').closest('.toast')!
    fireEvent.mouseEnter(item)
    act(() => { vi.advanceTimersByTime(5000) })
    expect(screen.getByText('두 번째')).toBeTruthy()

    // 개별 닫기 버튼으로 즉시 제거한다.
    const dismiss = item.querySelector('button[aria-label="알림 닫기"]')!
    fireEvent.click(dismiss)
    expect(screen.queryByText('두 번째')).toBeNull()
  } finally {
    vi.useRealTimers()
  }
})

test('Delta는 수익 증가를 좋음(녹색), 비용 증가를 나쁨(테라코타), 미지정은 중립으로 표시한다', () => {
  const { container } = render(
    <div>
      <Delta value="100" polarity="revenue" />
      <Delta value="-100" polarity="revenue" />
      <Delta value="100" polarity="cost" />
      <Delta value="-100" polarity="cost" />
      <Delta value="100" account="Data통화료" />
      <Delta value="100" account="이동망접속비용" />
      <Delta value="100" />
    </div>,
  )
  const spans = [...container.querySelectorAll('span')]
  expect(spans[0].className).toContain('delta-good')
  expect(spans[1].className).toContain('delta-bad')
  expect(spans[2].className).toContain('delta-bad')
  expect(spans[3].className).toContain('delta-good')
  expect(spans[4].className).toContain('delta-good')
  expect(spans[5].className).toContain('delta-bad')
  expect(spans[6].className).toContain('delta-neutral')
})

test('TermTooltip은 7개 핵심 용어 정의를 갖고 클릭·Escape로 툴팁을 열고 닫는다', () => {
  for (const term of ['갭', '소명', 'Ping', '원장', '계보', '기준 버전', 'Contingency'] as const) {
    expect(TERM_DEFINITIONS[term]).toBeTruthy()
  }
  render(<TermTooltip term="갭" />)
  const trigger = screen.getByRole('button', { name: '갭 설명 보기' })
  expect(screen.queryByRole('tooltip')).toBeNull()

  fireEvent.click(trigger)
  const tooltip = screen.getByRole('tooltip')
  expect(tooltip.textContent).toContain(TERM_DEFINITIONS['갭'])
  expect(trigger.getAttribute('aria-describedby')).toBe(tooltip.id)

  fireEvent.keyDown(trigger, { key: 'Escape' })
  expect(screen.queryByRole('tooltip')).toBeNull()
})

test('용어 설명은 포인터로 첫 클릭을 해도 닫히지 않고 바깥을 누르면 닫힌다', () => {
  render(<TermTooltip term="갭" />)
  const trigger = screen.getByRole('button', { name: '갭 설명 보기' })

  fireEvent.mouseEnter(trigger)
  act(() => trigger.focus())
  fireEvent.click(trigger)

  expect(screen.getByRole('tooltip')).toBeTruthy()
  fireEvent.pointerDown(document.body)
  expect(screen.queryByRole('tooltip')).toBeNull()
})

test('UnderlineTabs는 1차 밑줄 탭을 링크 또는 버튼으로 일관되게 그린다', () => {
  const onSelect = vi.fn()
  render(
    <MemoryRouter>
      <UnderlineTabs
        label="보기 전환"
        items={[
          { key: 'a', label: '확인할 제안', count: 3, active: true, onClick: () => onSelect('a') },
          { key: 'b', label: '분석 대화', to: '/agent?view=chat', active: false },
        ]}
      />
    </MemoryRouter>,
  )
  expect(screen.getByRole('tablist', { name: '보기 전환' })).toBeTruthy()
  expect(screen.getByRole('tab', { name: /확인할 제안/ }).getAttribute('aria-selected')).toBe('true')
  expect(screen.getByRole('link', { name: '분석 대화' })).toBeTruthy()
})

test('Empty는 설명과 다음 행동 슬롯을 일관되게 표시한다', () => {
  render(<Empty title="데이터 없음" description="아직 등록된 항목이 없습니다." action={<button type="button" className="btn primary">새로 만들기</button>} />)
  expect(screen.getByRole('heading', { name: '데이터 없음' })).toBeTruthy()
  expect(screen.getByText('아직 등록된 항목이 없습니다.')).toBeTruthy()
  expect(screen.getByRole('button', { name: '새로 만들기' })).toBeTruthy()
})

test('SortHeader는 aria-sort와 클릭 정렬을 제공한다', () => {
  const onToggle = vi.fn()
  render(
    <table>
      <thead>
        <tr>
          <SortHeader label="금액" direction="desc" onToggle={onToggle} align="right" />
        </tr>
      </thead>
    </table>,
  )
  const th = screen.getByRole('columnheader')
  expect(th.getAttribute('aria-sort')).toBe('descending')
  fireEvent.click(screen.getByRole('button', { name: /금액/ }))
  expect(onToggle).toHaveBeenCalledTimes(1)
})
