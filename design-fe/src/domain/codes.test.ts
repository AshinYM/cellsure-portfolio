import { expect, test } from 'vitest'
import { label } from './codes'

test('서버의 PLANNER 역할을 경영기획으로 표시하고 나머지 역할 코드를 유지한다', () => {
  expect(label('PLANNER')).toBe('경영기획')
  expect(label('ORG_MEMBER')).toBe('조직 담당자')
  expect(label('UNASSIGNED')).toBe('역할 미지정')
})
