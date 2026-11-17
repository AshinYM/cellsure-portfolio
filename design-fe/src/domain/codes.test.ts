import { expect, test } from 'vitest'
import { issueKindLabel, label } from './codes'

test('서버의 PLANNER 역할을 경영기획으로 표시하고 나머지 역할 코드를 유지한다', () => {
  expect(label('PLANNER')).toBe('경영기획')
  expect(label('ORG_MEMBER')).toBe('조직 담당자')
  expect(label('UNASSIGNED')).toBe('역할 미지정')
})

test('확인 필요 칸의 유형은 아는 값이면 종류를, 처음 보는 값이면 코드 대신 "확인 필요"를 적는다', () => {
  expect(issueKindLabel('TYPO')).toBe('값')
  // 서버가 유형을 늘려도(CELL-90) 영문 코드가 화면에 나오지 않는다. 문구는 detail.message가 맡는다.
  expect(issueKindLabel('OUTSIDE_INPUT_CELL')).toBe('확인 필요')
})
