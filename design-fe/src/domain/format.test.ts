import { expect, test } from 'vitest'
import { accountPolarity, deltaSentiment, deltaTone, formatAmount, formatDate, formatDateTime, formatDelta, formatDeltaRate, formatMonth, formatMonthLong, formatRate, percentToRatio, ratioToPercent, spokenAmount, joinKept, keepTogether, ledgerLabel } from './format'

test('음수 금액을 세모로 적는다', () => {
  expect(formatAmount('-25')).toBe('△25')
})

test('천 단위 구분 기호를 넣고 소수부는 그대로 둔다', () => {
  expect(formatAmount('1234567.50')).toBe('1,234,567.50')
  expect(formatAmount('100')).toBe('100')
})

test('값이 없으면 줄표, 숫자가 아니면 원문을 보인다', () => {
  expect(formatAmount(null)).toBe('—')
  expect(formatAmount('')).toBe('—')
  expect(formatAmount('3O')).toBe('3O')
})

test('음의 영은 괄호 없이 0으로 적는다', () => {
  expect(formatAmount('-0')).toBe('0')
})

test('차이는 부호를 항상 붙이고 0은 부호 없이 적는다', () => {
  expect(formatDelta('20')).toBe('+20')
  expect(formatDelta('-5')).toBe('△5')
  expect(formatDelta('0')).toBe('0')
  expect(formatDelta(null)).toBe('—')
  expect(formatDelta('n/a')).toBe('n/a')
})

test('차이의 방향을 알려 준다', () => {
  expect(deltaTone('20')).toBe('up')
  expect(deltaTone('-5')).toBe('down')
  expect(deltaTone('0')).toBe('flat')
})

test('비율을 소수 첫째 자리 백분율로 적는다', () => {
  expect(formatRate('-0.075')).toBe('△7.5%')
  expect(formatRate('0.96')).toBe('96.0%')
  expect(formatRate('0.9375')).toBe('93.8%')
  expect(formatRate(null)).toBe('—')
  expect(formatRate('abc')).toBe('—')
})

test('월과 시각을 짧게 적는다', () => {
  expect(formatMonth('2026-04-01')).toBe('2026-04')
  expect(formatMonth(null)).toBe('—')
  expect(formatMonthLong('2026-04-01')).toBe('2026년 4월')
  expect(formatMonthLong(null)).toBe('—')
  expect(formatDateTime('2026-11-08T14:20:00+09:00')).toBe('11-08 14:20')
  expect(formatDateTime(null)).toBe('—')
  expect(formatDate('2026-11-01T09:00:00+09:00')).toBe('2026-11-01')
  expect(formatDate(null)).toBe('—')
})

test('시각은 서버가 어느 시간대로 주든 한국 시간으로 적는다', () => {
  expect(formatDateTime('2026-11-08T14:20:00+09:00')).toBe('11-08 14:20')
  expect(formatDateTime('2026-11-08T05:20:00Z')).toBe('11-08 14:20')
  expect(formatDateTime('2026-11-08T20:30:00Z')).toBe('11-09 05:30')
  expect(formatDateTime('날짜 아님')).toBe('날짜 아님')
})

test('1에 못 미치는 비율은 반올림해도 100.0%로 적지 않는다', () => {
  expect(formatRate('0.9996')).toBe('99.9%')
  expect(formatRate('1')).toBe('100.0%')
  expect(formatRate('0.57')).toBe('57.0%')
})

test('세모로 적은 음수는 읽을 때 음수라고 말한다', () => {
  expect(spokenAmount('△25')).toBe('음수 25')
  expect(spokenAmount('1,200')).toBe('1,200')
  expect(spokenAmount('(조회 실패)')).toBe('(조회 실패)')
})

test('증감률은 부호를 붙여 백분율로 적는다', () => {
  expect(formatDeltaRate('0.3')).toBe('+30.0%')
  expect(formatDeltaRate('-0.075')).toBe('△7.5%')
  expect(formatDeltaRate('0')).toBe('0.0%')
  expect(formatDeltaRate(null)).toBe('—')
})

test('백분율 입력을 비율 문자열로 바꾼다(부동소수 오차 없이)', () => {
  expect(percentToRatio('5')).toBe('0.05')
  expect(percentToRatio('10')).toBe('0.1')
  expect(percentToRatio('12.5')).toBe('0.125')
  expect(percentToRatio('150')).toBe('1.5')
  expect(percentToRatio('0')).toBe('0')
  expect(percentToRatio('0.1')).toBe('0.001')
})

test('비율 문자열을 백분율 숫자로 바꾼다', () => {
  expect(ratioToPercent('0.05')).toBe('5')
  expect(ratioToPercent('0.125')).toBe('12.5')
  expect(ratioToPercent('1')).toBe('100')
  expect(ratioToPercent('0.001')).toBe('0.1')
  expect(ratioToPercent('0')).toBe('0')
})

test('한 덩어리 말은 띄어쓰기에서 줄을 바꾸지 않는다', () => {
  expect(keepTogether('계획 174,994,116')).toBe('계획\u00A0174,994,116')
})

test('덩어리 사이 · 에서만 줄을 바꾸게 잇는다', () => {
  // Arrange
  const parts = ['계획 대비 −19,570', '계획 174,994,116', '']

  // Act
  const joined = joinKept(parts)

  // Assert
  expect(joined).toBe('계획\u00A0대비\u00A0−19,570 · 계획\u00A0174,994,116')
})

test('계정 이름으로 수익·비용 성격을 분류한다', () => {
  expect(accountPolarity('매출액')).toBe('revenue')
  expect(accountPolarity('Data통화료')).toBe('revenue')
  expect(accountPolarity('영업이익')).toBe('revenue')
  expect(accountPolarity('영업비용')).toBe('cost')
  expect(accountPolarity('이동망접속비용')).toBe('cost')
  expect(accountPolarity('무형자산상각비')).toBe('cost')
  expect(accountPolarity('조사분석비')).toBe('cost')
  expect(accountPolarity('기지국임차료')).toBe('cost')
  expect(accountPolarity('알 수 없는 항목')).toBe('neutral')
  expect(accountPolarity(null)).toBe('neutral')
})

test('증감의 호악을 계정 성격에 맞게 판정한다(수익 증가=좋음, 비용 증가=나쁨)', () => {
  expect(deltaSentiment('100', 'revenue')).toBe('good')
  expect(deltaSentiment('-100', 'revenue')).toBe('bad')
  expect(deltaSentiment('100', 'cost')).toBe('bad')
  expect(deltaSentiment('-100', 'cost')).toBe('good')
  expect(deltaSentiment('100', 'neutral')).toBe('neutral')
  expect(deltaSentiment('-100', 'neutral')).toBe('neutral')
  expect(deltaSentiment('0', 'revenue')).toBe('neutral')
})

test('원장 표시 이름은 양식(첨부1)을 빼고 조직_연도로 잇는다(12/4 FE 정리)', () => {
  expect(ledgerLabel('조직A 첨부1 2026')).toBe('조직A_2026')
  expect(ledgerLabel('ORG-A · 첨부1 · 2026')).toBe('ORG-A_2026')
  expect(ledgerLabel('마케팅 본부 첨부1 2027')).toBe('마케팅 본부_2027')
  expect(ledgerLabel(' 조직B  첨부1  2026 ')).toBe('조직B_2026')
  expect(ledgerLabel('따로 지은 이름')).toBe('따로 지은 이름')
  expect(ledgerLabel('조직A 2026')).toBe('조직A 2026')
})

