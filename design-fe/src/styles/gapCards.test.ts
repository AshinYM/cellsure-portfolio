import { expect, test } from 'vitest'
import { readFileSync } from 'node:fs'

// 갭 목록이 카드로 접힐 때(컨테이너 720px 미만)의 CSS만 잘라 규칙을 확인한다.
const tablesCss = readFileSync(`${import.meta.dirname}/responsive/tables.css`, 'utf8')
const cardBlock = tablesCss.slice(tablesCss.indexOf('@container (width < 720px)'))

test('칸 수가 홀수인 갭 카드는 마지막 칸이 카드 폭을 모두 채운다 (G1-H01 칸 정렬)', () => {
  expect(cardBlock).toMatch(/\.gaps tbody td:last-child:nth-child\(even\)\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/)
})

test('갭 카드의 보조 숫자는 칸 왼쪽에 맞춘다', () => {
  expect(cardBlock).toMatch(/\.gaps tbody td small\s*\{[^}]*justify-content:\s*flex-start/)
})
