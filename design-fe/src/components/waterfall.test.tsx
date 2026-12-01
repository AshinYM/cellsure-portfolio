import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { WaterfallChart } from './viz'

const steps = [
  { amount: '556200', from: '0', to: '556200' },
  { amount: '-10679', from: '556200', to: '545521', organizationId: 'org-c' },
  { amount: '545521', from: '0', to: '545521' },
]

test('워터폴은 축을 합계 근처부터 시작해 작은 증감도 막대로 보이고, 생략을 알린다', () => {
  const { container } = render(<WaterfallChart steps={steps} label="계획 → 승인 추정" labels={['계획 합계', '조직C', '승인 추정 합계']} />)

  const bars = [...container.querySelectorAll<SVGRectElement>('rect.chart-bar')]
  const delta = Number(bars[1].getAttribute('height'))
  // 플롯 높이 144 가운데 증감 막대가 눈에 띄는 크기(20 이상)여야 한다.
  expect(delta).toBeGreaterThanOrEqual(20)
  expect(screen.getByText(/세로축은 .*부터 시작합니다/)).toBeTruthy()
})
