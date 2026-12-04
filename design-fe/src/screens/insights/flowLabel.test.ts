import { expect, test } from 'vitest'
import { fitLabel } from './flowLabel'

test('노드 제목은 박스 폭을 넘으면 잘라 말줄임표를 붙이고, 들어가면 그대로 둔다', () => {
  expect(fitLabel('단말 경쟁 판촉', 178)).toBe('단말 경쟁 판촉')
  const long = '신규 플래그십 단말 경쟁 대응으로 대리점 판촉 프로모션 확대'
  const cut = fitLabel(long, 178)
  expect(cut.endsWith('…')).toBe(true)
  expect(cut.length).toBeLessThan(long.length)
  expect(long.startsWith(cut.slice(0, -1))).toBe(true)
})
