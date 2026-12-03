/**
 * Agent 답변(agent_run_reply_text)의 숫자 출처 각주 읽기(FR-M6-04).
 * 표기는 ai-data/analysis의 출력을 따른다: 본문의 [REF-01] 표기와, 끝의 "출처" 목록.
 * 분석 QnA(#715)는 원장 수치 [DATA-01] 줄, 생략 줄 `[DATA] 외 M건`, 소명 인용 [REF-01] 줄(끝에 ` · 근거 ID <doc_id>`) 순으로 적는다.
 * 일반 마크다운 각주([^1]: …)와 [1] 표기도 읽는다. 읽기만 하며 본문의 숫자는 고치거나 계산하지 않는다.
 */

export interface SourceNote { label: string; text: string }
/** more: 길이 상한으로 생략한 원장 출처 안내(`외 12건`). 생략이 없으면 없다. */
export interface ParsedReply { body: string; sources: SourceNote[]; more?: string }
export type BodySegment = { text: string } | { cite: string }

const DEFINITION = /^\s*(?:[-*•]\s+)?(?:\*\*)?\[(\^?\d+|REF-\d{2,}|DATA-\d{2,})\](?:\*\*)?:?\s*(\S.*)$/
const SECTION_HEADING = /^\s*(?:#{1,6}\s*)?(?:\d+\.\s*)?(?:\*\*)?(?:근거\s*)?(?:출처|각주)(?:\s*원문)?(?:\s*목록)?(?:\*\*)?:?\s*$/
const SEPARATOR = /^\s*-{3,}\s*$/
const MORE = /^\s*\[DATA\]\s*(외\s*\d+\s*건)\s*$/
/** 출처 줄 끝의 근거 문서 ID. 계정 키에 공백이 있을 수 있어 줄 끝까지 읽는다. */
const SOURCE_ID = /\s+·\s+근거 ID\s+(\S.*)$/
/** Agent가 답 끝에 붙이는 점검 문구. 각주 목록 뒤에 오므로 먼저 떼어 두었다가 본문에 다시 붙인다. */
const CHECK_NOTE = /\n\n※ 점검:[\s\S]*$/
const MARK = /\[(\^?\d+|REF-\d{2,}|DATA-\d{2,})\]/g

const normalizeLabel = (raw: string): string => raw.replace('^', '')
const isSkippable = (line: string): boolean => line.trim() === '' || SEPARATOR.test(line) || SECTION_HEADING.test(line)

/** 끝에서부터 이어진 각주 줄(과 빈 줄·제목·구분선)의 시작 위치와 읽은 각주. 목록이 없으면 start = lines.length. */
function trailingDefinitions(lines: string[]): { start: number; found: Array<{ label: string; text: string; bare: boolean }>; more?: string } {
  const found: Array<{ label: string; text: string; bare: boolean }> = []
  let more: string | undefined
  let start = lines.length
  for (let index = lines.length - 1; index >= 0; index -= 1) {
    const match = DEFINITION.exec(lines[index])
    const moreMatch = MORE.exec(lines[index])
    if (match) {
      found.unshift({ label: normalizeLabel(match[1]), text: match[2].trim(), bare: /^\d+$/.test(match[1]) })
    } else if (moreMatch) {
      more = moreMatch[1].replace(/\s+/g, ' ')
    } else if (!isSkippable(lines[index])) {
      break
    }
    start = index
  }
  return { start, found, more }
}

export function splitFootnotes(reply: string): ParsedReply {
  const checkNote = CHECK_NOTE.exec(reply)?.[0] ?? ''
  const main = checkNote ? reply.slice(0, reply.length - checkNote.length) : reply
  const lines = main.split('\n')
  const { start, found, more } = trailingDefinitions(lines)
  const bodyText = lines.slice(0, start).join('\n')
  // [1] 표기는 숫자 목록과 같아 보이므로 본문에 같은 표기가 있을 때만 각주로 본다.
  const valid = found.filter((note) => !note.bare || bodyText.includes(`[${note.label}]`))
  if (valid.length === 0) return { body: reply, sources: [] }
  const sources = valid.filter((note, index) => valid.findIndex((other) => other.label === note.label) === index).map(({ label, text }) => ({ label, text }))
  return { body: bodyText.trimEnd() + checkNote, sources, ...(more ? { more } : {}) }
}

/** 본문을 각주 표기가 있는 곳에서 나눈다. 목록에 없는 번호의 표기는 글자 그대로 둔다. */
export function bodySegments(body: string, sources: readonly SourceNote[]): BodySegment[] {
  const known = new Set(sources.map((source) => source.label))
  const segments: BodySegment[] = []
  let last = 0
  for (const match of body.matchAll(MARK)) {
    const label = normalizeLabel(match[1])
    if (!known.has(label)) continue
    if (match.index > last) segments.push({ text: body.slice(last, match.index) })
    segments.push({ cite: label })
    last = match.index + match[0].length
  }
  if (last < body.length) segments.push({ text: body.slice(last) })
  return segments
}

/** 출처 줄 끝의 근거 문서 ID(`reason-<소명 ID>-<계정>`). 없으면 null. */
export function sourceDocId(text: string): string | null {
  return SOURCE_ID.exec(text)?.[1].trim() ?? null
}

/** 화면에 보일 출처 문구. 근거 ID는 파일명으로 대신 보이므로 글자에서 뗀다. */
export function withoutSourceId(text: string): string {
  return text.replace(SOURCE_ID, '').trim()
}
