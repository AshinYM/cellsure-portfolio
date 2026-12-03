import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'

// origin/frontend e38ec97 기준. 토큰 연결만으로 기존 디자인 값이 바뀌지 않도록 고정한다.
const deployed: Record<string, string> = {
  "--cellsure-color-background-canvas": "light-dark(#f5f7f5, #0b0e0c)",
  "--cellsure-color-background-sidebar": "light-dark(#eef1ee, #0f1311)",
  "--cellsure-color-background-subtle": "light-dark(#f4f6f4, #1b211e)",
  "--color-neutral": "light-dark(#e8ece8, #232a26)",
  "--color-background-card": "light-dark(#ffffff, #141917)",
  "--color-border": "light-dark(#e1e5e1, #262d29)",
  "--color-border-emphasized": "light-dark(#cdd3ce, #3a433d)",
  "--color-text-primary": "light-dark(#161b18, #e9edea)",
  "--cellsure-color-text-emphasis": "light-dark(#3a433d, #c5cdc7)",
  "--color-text-secondary": "light-dark(#525c56, #a3aea7)",
  "--color-accent": "light-dark(#3a744c, #7fbf92)",
  "--color-text-accent": "light-dark(#2c5d3b, #9dd4ad)",
  "--color-on-accent": "light-dark(#ffffff, #0d1a11)",
  "--color-accent-muted": "light-dark(#dceadd, #1c2f24)",
  "--cellsure-color-on-accent-muted": "light-dark(#234a30, #b6ddc1)",
  "--cellsure-color-gap": "light-dark(#d97656, #e08a6c)",
  "--cellsure-color-text-gap": "light-dark(#a3482b, #f0a78e)",
  "--cellsure-color-background-gap": "light-dark(#fcefe9, #2f1e18)",
  "--cellsure-color-gap-hatch": "light-dark(#d976563d, #e08a6c47)",
  "--shadow-low": "light-dark(0 1px 0 rgb(22 27 24 / 0.04), 0 1px 0 rgb(0 0 0 / 0.3))",
  "--cellsure-shadow-selected": "light-dark(0 1px 2px rgb(22 27 24 / 0.06), 0 1px 2px rgb(0 0 0 / 0.4))",
  "--cellsure-shadow-card": "light-dark(0 1px 2px rgb(22 27 24 / 0.05), 0 1px 3px rgb(0 0 0 / 0.45)), light-dark(0 4px 16px -8px rgb(22 27 24 / 0.1), 0 0 0 transparent)",
  "--shadow-med": "light-dark(0 8px 24px rgb(22 27 24 / 0.12), 0 8px 24px rgb(0 0 0 / 0.5))",
  "--shadow-high": "light-dark(0 20px 60px rgb(22 27 24 / 0.18), 0 20px 60px rgb(0 0 0 / 0.6))",
  "--cellsure-font-size-sm": "12px",
  "--cellsure-font-size-base": "14px",
  "--cellsure-font-size-lg": "16px",
  "--cellsure-font-size-xl": "19px",
  "--cellsure-font-size-2xl": "22px",
  "--cellsure-font-size-3xl": "26px",
  "--cellsure-font-size-4xl": "30px",
  "--radius-inner": "6px",
  "--radius-element": "8px",
  "--radius-container": "12px",
  "--cellsure-sheet-row-height": "28px",
  "--cellsure-shell-header-height": "52px",
  "--size-element-md": "32px",
  "--size-element-lg": "36px",
  "--cellsure-size-touch": "44px",
  "--ease-standard": "cubic-bezier(0.25, 0.1, 0.25, 1)",
  "--ease-entrance": "cubic-bezier(.22, 1, .36, 1)",
  "--ease-move": "cubic-bezier(.28, 1.32, .58, 1)",
  "--cellsure-duration-press": "80ms",
  "--duration-fast": "150ms",
  "--duration-medium": "220ms",
  "--cellsure-duration-stagger": "50ms",
  "--font-family-body": "'Pretendard Variable', Pretendard, -apple-system, BlinkMacSystemFont, 'Apple SD Gothic Neo', 'Malgun Gothic', 'Noto Sans KR', system-ui, sans-serif",
  "--cellsure-font-family-brand": "'Nanum Myeongjo', NanumMyeongjo, '나눔명조', 'Noto Serif KR', AppleMyungjo, 'Iowan Old Style', Batang, serif",
  "--font-family-code": "ui-monospace, 'SF Mono', Menlo, Consolas, monospace"
}

// 실제 문서 루트에 함께 적용되는 테마 연결까지 검사한다.
const source = ['tokens.css', 'base.css'].map(file => readFileSync(`${import.meta.dirname}/${file}`, 'utf8'))
  .join('\n').replace(/\/\*[\s\S]*?\*\//g, '')
const tokens = Object.fromEntries([...source.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(match => [match[1], match[2]]))

function resolve(name: string, parents: readonly string[] = []): string {
  if (parents.includes(name)) throw new Error(`토큰 순환 참조: ${name}`)
  if (!(name in tokens)) throw new Error(`정의되지 않은 토큰: ${name}`)
  return tokens[name].replace(/var\((--[\w-]+)\)/g, (_, next: string) => resolve(next, [...parents, name]))
}

test.each(Object.entries(deployed))('%s의 기존 디자인 값을 보존한다', (name, value) => {
  expect(resolve(name)).toBe(value)
})

test('화면 스타일과 차트는 기존 공용 토큰 이름을 새로 소비하지 않는다', () => {
  const legacy = new Set([
    '--bg', '--side', '--surface', '--surface-2', '--card', '--line',
    '--line-strong', '--ink', '--ink-2', '--muted', '--brand', '--brand-strong',
    '--on-brand', '--sage', '--sage-ink', '--gap', '--gap-ink', '--gap-soft',
    '--gap-hatch', '--shadow-xs', '--shadow-sm', '--shadow-card', '--shadow-md', '--shadow-xl',
    '--fs-1', '--fs-2', '--fs-3', '--fs-4', '--fs-5', '--fs-6',
    '--fs-7', '--r-sm', '--r-md', '--r-lg', '--row', '--bar',
    '--btn-sm', '--btn-md', '--btn-lg', '--ease', '--ease-settle', '--ease-release',
    '--motion-press', '--motion-fast', '--motion-enter', '--motion-stagger', '--sans', '--serif',
    '--mono',
  ])
  expect([...legacy].filter(name => name in tokens)).toEqual([])
  const sources = import.meta.glob<string>(['../**/*.css', '../**/*.tsx', '!../**/*.test.tsx', '!./tokens.css'], {
    query: '?raw', import: 'default', eager: true,
  })
  const remaining = Object.entries(sources)
    .flatMap(([file, source]) => [...source.matchAll(/var\((--[\w-]+)/g)]
      .filter(match => legacy.has(match[1])).map(match => `${file}: ${match[1]}`))
  expect([...new Set(remaining)]).toEqual([])
})

test('고정 밀도의 업무 글자는 Astryx의 터치·접근성 글자 크기를 덮어쓰지 않는다', () => {
  expect(Object.keys(tokens).filter(name => /^--(?:font-size-|text-.*-size$)/.test(name))).toEqual([])
})
