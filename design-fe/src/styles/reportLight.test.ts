import { expect, test } from 'vitest'
import { readFileSync } from 'node:fs'

// 운영 빌드(lightningcss)는 light-dark()를 :root에서 계산한 변수로 바꾼다.
// 그래서 보고서에 color-scheme: light만 걸면 이미 어두운 값으로 정해진 토큰을 물려받는다.
// 보고서 블록이 tokens.css의 light-dark 토큰마다 밝은 쪽 값을 직접 다시 지정하는지 확인한다.
const tokensCss = readFileSync(`${import.meta.dirname}/tokens.css`, 'utf8')
const layoutCss = readFileSync(`${import.meta.dirname}/agent-layout.css`, 'utf8')

function lightValue(raw: string): string {
  // light-dark(A, B)에서 A만 남긴다. 괄호 안의 쉼표(rgb 등)는 건너뛴다.
  let out = ''
  let index = 0
  while (index < raw.length) {
    const start = raw.indexOf('light-dark(', index)
    if (start < 0) { out += raw.slice(index); break }
    out += raw.slice(index, start)
    let depth = 0
    let cursor = start + 'light-dark('.length
    const argStart = cursor
    let comma = -1
    for (; cursor < raw.length; cursor += 1) {
      const ch = raw[cursor]
      if (ch === '(') depth += 1
      else if (ch === ')') { if (depth === 0) break; depth -= 1 }
      else if (ch === ',' && depth === 0 && comma < 0) comma = cursor
    }
    out += raw.slice(argStart, comma).trim()
    index = cursor + 1
  }
  return out.replace(/\s+/g, ' ').trim()
}

const themed = [...tokensCss.matchAll(/^\s*(--[a-z0-9-]+):\s*(.*light-dark\(.*);\s*$/gm)].map(([, name, value]) => [name, lightValue(value)] as const)
const reportBlock = /\.agent-report-document\s*\{([^}]*--card[^}]*)\}/.exec(layoutCss)?.[1] ?? ''

test('다크 모드에서도 보고서는 모든 색 토큰을 밝은 값으로 다시 지정한다', () => {
  expect(themed.length).toBeGreaterThan(10)
  for (const [name, value] of themed) {
    const declared = new RegExp(`${name}:\\s*([^;]+);`).exec(reportBlock)?.[1].replace(/\s+/g, ' ').trim()
    expect(declared, name).toBe(value)
  }
  expect(reportBlock).toMatch(/color-scheme:\s*light/)
})

test('보고서 안의 p·제목·small 글자색(Astryx 기본 규칙)도 밝은 종이에 맞는 우리 토큰을 쓴다', () => {
  expect(reportBlock).toMatch(/--color-text-primary:\s*var\(--ink\);/)
  expect(reportBlock).toMatch(/--color-text-secondary:\s*var\(--muted\);/)
  expect(reportBlock).toMatch(/--color-border:\s*var\(--line\);/)
})
