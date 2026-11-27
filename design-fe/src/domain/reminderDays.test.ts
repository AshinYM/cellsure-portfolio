import { expect, test } from 'vitest'
import { daysToInput, daysToRule, describeDays, parseDays, ruleToDays } from './reminderDays'

test('빈 칸은 일수가 없다는 뜻이다', () => {
  expect(parseDays('')).toEqual({ days: [] })
  expect(parseDays('  ')).toEqual({ days: [] })
})

test('쉼표나 공백으로 나눈 정수를 오름차순으로 읽는다', () => {
  expect(parseDays('7, 3')).toEqual({ days: [3, 7] })
  expect(parseDays('3 7，1')).toEqual({ days: [1, 3, 7] })
  expect(parseDays('0')).toEqual({ days: [0] })
  expect(parseDays('60')).toEqual({ days: [60] })
})

test.each([
  ['1.5', '정수'],
  ['-1', '정수'],
  ['abc', '정수'],
  ['61', '0~60'],
  ['3,3', '중복'],
  ['1,2,3,4,5,6,7,8', '7개'],
])('%s는 오류 "%s"를 낸다', (text, reason) => {
  const result = parseDays(text)
  expect('error' in result && result.error).toContain(reason)
})

test('7개까지는 받는다', () => {
  expect(parseDays('1,2,3,4,5,6,7')).toEqual({ days: [1, 2, 3, 4, 5, 6, 7] })
})

test('저장 값은 없으면 생략, 하나면 정수, 여럿이면 목록이다', () => {
  expect(daysToRule([])).toBeUndefined()
  expect(daysToRule([3])).toBe(3)
  expect(daysToRule([3, 7])).toEqual([3, 7])
})

test('서버 값은 정수 하나나 목록 어느 쪽이든 읽고, 형식이 틀린 값은 버린다', () => {
  expect(ruleToDays(undefined)).toEqual([])
  expect(ruleToDays(5)).toEqual([5])
  expect(ruleToDays([7, 3, 3])).toEqual([3, 7])
  expect(ruleToDays('x')).toEqual([])
  expect(ruleToDays([3, 'x', 99])).toEqual([3])
})

test('입력란 문자열과 안내 문구를 만든다', () => {
  expect(daysToInput([3, 7])).toBe('3, 7')
  expect(daysToInput([])).toBe('')
  expect(describeDays([])).toBe('')
  expect(describeDays([3, 7])).toBe('3일·7일')
})
