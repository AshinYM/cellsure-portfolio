import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'

const boardCss = readFileSync(`${import.meta.dirname}/shell/board.css`, 'utf8')

test('상단 띠 높이를 한 변수로 정하고 사이드바 로고 칸도 같은 높이로 맞춘다', () => {
  expect(boardCss).toMatch(/--cellsure-shell-band-height:\s*\d+px/)
  expect(boardCss).toMatch(/\.astryx-top-nav\s*\{[^}]*block-size:\s*var\(--cellsure-shell-band-height\)/)
  expect(boardCss).toMatch(/\.shell-wordmark\s*\{[^}]*block-size:\s*var\(--cellsure-shell-band-height\)/)
})

test('로고 그림은 띠 높이에 비례해 커진다', () => {
  expect(boardCss).toMatch(/\.shell-wordmark img\s*\{[^}]*block-size:\s*calc\(var\(--cellsure-shell-band-height\)/)
})

test('로고 글자는 안쪽 글자 요소에 직접 크기를 준다(디자인 시스템 기본 크기 덮어쓰기)', () => {
  expect(boardCss).toMatch(/\.shell-wordmark span:not\(:has\(\*\)\)\s*\{[^}]*font-size:\s*28px/)
})
