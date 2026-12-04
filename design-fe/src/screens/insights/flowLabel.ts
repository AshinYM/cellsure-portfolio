/** SVG text는 말줄임이 없다. 노드 제목을 박스 폭에 맞춰 자른다(QA 인사이트 #2). 한글·전각은 1em, 그 밖은 0.6em로 어림한다. */
const FONT_PX = 13
const ELLIPSIS = '…'

const widthOf = (char: string) => (/[ᄀ-ᇿ　-鿿가-힯＀-￯]/.test(char) ? FONT_PX : FONT_PX * 0.6)

export function fitLabel(text: string, maxPx: number): string {
  const chars = [...text]
  const total = chars.reduce((sum, char) => sum + widthOf(char), 0)
  if (total <= maxPx) return text
  const room = maxPx - widthOf(ELLIPSIS)
  let used = 0
  let kept = ''
  for (const char of chars) {
    if (used + widthOf(char) > room) break
    used += widthOf(char)
    kept += char
  }
  return `${kept.trimEnd()}${ELLIPSIS}`
}
