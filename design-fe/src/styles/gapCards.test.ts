import { expect, test } from 'vitest'
import { readFileSync } from 'node:fs'

// 갭 목록이 카드로 접힐 때(컨테이너 600px 미만)의 CSS만 잘라 규칙을 확인한다.
const tablesCss = readFileSync(`${import.meta.dirname}/responsive/tables.css`, 'utf8')
const cardBlock = tablesCss.slice(tablesCss.indexOf('@container (width < 600px)'))

test('칸 수가 홀수인 갭 카드는 마지막 칸이 카드 폭을 모두 채운다 (G1-H01 칸 정렬)', () => {
  expect(cardBlock).toMatch(/\.gaps tbody td:last-child:nth-child\(even\)\s*\{[^}]*grid-column:\s*1\s*\/\s*-1/)
})

test('갭 카드의 보조 숫자는 칸 왼쪽에 맞춘다', () => {
  expect(cardBlock).toMatch(/\.gaps tbody td small\s*\{[^}]*justify-content:\s*flex-start/)
})

const tableCss = readFileSync(`${import.meta.dirname}/gap-analysis/table.css`, 'utf8')

test('갭 목록은 상세 패널 옆 데스크톱 폭(1280px 화면 약 610px)에서 표로 보이고 600px 미만에서만 카드로 접힌다', () => {
  for (const css of [tablesCss, tableCss]) {
    expect(css).toContain('@container (width < 600px)')
    expect(css).not.toContain('@container (width < 720px)')
  }
})

test('조직 묶음 줄은 왼쪽 정렬이고 칸 수를 이름 옆 한 줄에 둔다', () => {
  expect(tablesCss).toMatch(/\.gaps \.gap-organization-row th\s*\{[^}]*text-align:\s*start/)
  expect(tablesCss).toMatch(/\.gaps \.gap-organization-row small\s*\{[^}]*display:\s*inline/)
})

test('사유 모아 보기 표는 높이를 제한해 표 안에서 스크롤하고 열 이름을 위에 고정한다', () => {
  expect(tableCss).toMatch(/\.reason-table-wrap\s*\{[^}]*max-height:\s*62dvh[^}]*overflow:\s*auto/)
  expect(tableCss).toMatch(/\.reason-table-wrap \.reason-table thead th\s*\{[^}]*position:\s*sticky[^}]*top:\s*0/)
})

const layoutCss = readFileSync(`${import.meta.dirname}/gap-analysis/layout.css`, 'utf8')

test('갭 목록 카드와 선택한 갭 상세는 같은 높이로 나란히 선다', () => {
  expect(layoutCss).toMatch(/\.gap-layout\s*\{[^}]*align-items:\s*stretch/)
  expect(layoutCss).toMatch(/\.gap-layout > \.panel\.detail\s*\{[^}]*position:\s*static/)
})

test('갭 목록 카드는 상세 카드 높이에 맞춰 줄고 표 안에서 스크롤한다', () => {
  expect(layoutCss).toMatch(/\.gap-layout > \.gap-list-card\s*\{[^}]*contain:\s*size/)
  expect(layoutCss).toMatch(/\.gap-layout > \.gap-list-card \.gaps-wrap\s*\{[^}]*flex:\s*1/)
})

const settingsCss = readFileSync(`${import.meta.dirname}/settings.css`, 'utf8')

test('변경 이력 날짜 칸은 다른 입력처럼 테두리와 높이를 갖는다', () => {
  expect(settingsCss).toMatch(/\.settings-date input\s*\{[^}]*border:[^}]*min-height:\s*var\(--size-element-md\)/)
})

test('조직별 수신자 표는 안에서 스크롤하고 머리줄을 고정한다', () => {
  expect(settingsCss).toMatch(/\.settings-recipient-wrap\s*\{[^}]*max-height:[^}]*overflow:\s*auto/)
  expect(settingsCss).toMatch(/\.settings-recipient-wrap \.settings-recipient-table thead th\s*\{[^}]*position:\s*sticky[^}]*top:\s*0/)
})
