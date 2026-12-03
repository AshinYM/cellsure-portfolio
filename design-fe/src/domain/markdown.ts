/**
 * Agent 답(agent_run_reply_text)에 섞인 마크다운 일부(제목·굵게·목록·표·구분선)를 화면 블록으로 읽는다.
 * HTML로 바꾸지 않고 구조만 돌려준다(화면은 React 요소로 그린다). 숫자와 글자는 고치거나 계산하지 않는다.
 */

export interface Inline { text: string; bold?: true }

export type Block =
  | { kind: 'heading'; text: string }
  | { kind: 'paragraph'; text: string }
  | { kind: 'list'; ordered: boolean; items: string[] }
  | { kind: 'table'; header: string[]; rows: string[][]; numeric: boolean[] }

const BOLD = /\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__/g
const HEADING = /^\s{0,3}#{1,6}\s+(.+?)\s*#*\s*$/
const BULLET = /^\s*[-*•]\s+(.*)$/
const ORDERED = /^\s*\d+[.)]\s+(.*)$/
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/
const TABLE_ROW = /^\s*\|.*\|\s*$/
const TABLE_DIVIDER = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$/
/** 숫자 칸: 부호·증감 표시(△▲▼)·천 단위 쉼표·소수·%·금액 단위. 값은 읽기만 한다. */
const NUMERIC_CELL = /^[-+−△▲▼]?\s*[\d,]+(?:\.\d+)?\s*(?:%|%p|원|천원|백만원|억원|조원|건|개)?$/

export function parseInline(text: string): Inline[] {
  const parts: Inline[] = []
  let last = 0
  for (const match of text.matchAll(BOLD)) {
    if (match.index > last) parts.push({ text: text.slice(last, match.index) })
    parts.push({ text: match[1] ?? match[2], bold: true })
    last = match.index + match[0].length
  }
  if (last < text.length) parts.push({ text: text.slice(last) })
  return parts
}

const cellsOf = (line: string): string[] => line.trim().replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim())

function readTable(lines: readonly string[], start: number): { block: Block; next: number } | null {
  if (!TABLE_ROW.test(lines[start]) || !TABLE_DIVIDER.test(lines[start + 1] ?? '')) return null
  const header = cellsOf(lines[start])
  let next = start + 2
  const rows: string[][] = []
  while (next < lines.length && TABLE_ROW.test(lines[next])) {
    rows.push(cellsOf(lines[next]))
    next += 1
  }
  const numeric = header.map((_, column) => rows.length > 0 && rows.every((row) => !row[column] || NUMERIC_CELL.test(row[column])))
  return { block: { kind: 'table', header, rows, numeric }, next }
}

function readList(lines: readonly string[], start: number): { block: Block; next: number } | null {
  const ordered = ORDERED.test(lines[start])
  const pattern = ordered ? ORDERED : BULLET
  if (!ordered && !BULLET.test(lines[start])) return null
  const items: string[] = []
  let next = start
  while (next < lines.length && pattern.test(lines[next])) {
    items.push(pattern.exec(lines[next])![1].trim())
    next += 1
  }
  return { block: { kind: 'list', ordered, items }, next }
}

export function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r\n?/g, '\n').split('\n')
  const blocks: Block[] = []
  let paragraph: string[] = []
  const flush = () => {
    if (paragraph.length > 0) blocks.push({ kind: 'paragraph', text: paragraph.join('\n') })
    paragraph = []
  }
  let index = 0
  while (index < lines.length) {
    const line = lines[index]
    const structured = readTable(lines, index) ?? readList(lines, index)
    if (structured) {
      flush()
      blocks.push(structured.block)
      index = structured.next
      continue
    }
    const heading = HEADING.exec(line)
    if (heading) {
      flush()
      blocks.push({ kind: 'heading', text: heading[1] })
    } else if (line.trim() === '' || RULE.test(line)) {
      flush()
    } else {
      paragraph.push(line.trimEnd())
    }
    index += 1
  }
  flush()
  return blocks
}
