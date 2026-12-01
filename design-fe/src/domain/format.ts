// 금액은 서버가 준 십진 문자열을 그대로 다룬다. 부동소수점으로 바꾸지 않는다.

const EMPTY = '—'
const DECIMAL = /^(-?)(\d+)(?:\.(\d+))?$/

export const decimalAmount = (amount: string | null | undefined): string | null =>
  amount != null && DECIMAL.test(amount) ? amount : null

// 십진수 문자열을 공통 자릿수의 정수로 맞춰 계산한다.
export function sumAmounts(values: string[]): string {
  const parts = values.map((value) => value.split('.'))
  const scale = Math.max(0, ...parts.map(([, fraction]) => fraction?.length ?? 0))
  const minor = parts.reduce((sum, [whole, fraction = '']) => sum + BigInt(whole + fraction.padEnd(scale, '0')), 0n)
  const sign = minor < 0n ? '-' : ''
  const digits = (minor < 0n ? -minor : minor).toString().padStart(scale + 1, '0')
  const point = digits.length - scale
  const fraction = digits.slice(point).replace(/0+$/, '')
  return sign + digits.slice(0, point) + (fraction ? `.${fraction}` : '')
}

export function amountDifference(after: string | null, before: string | null): string | null {
  if (after == null || before == null) return null
  return sumAmounts([after, before.startsWith('-') ? before.slice(1) : `-${before}`])
}

function group(integer: string): string {
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

function parts(value: string): { negative: boolean; body: string } | null {
  const match = DECIMAL.exec(value.trim())
  if (!match) return null
  const [, sign, integer, fraction] = match
  const isZero = /^0+$/.test(integer) && (!fraction || /^0+$/.test(fraction))
  return { negative: sign === '-' && !isZero, body: group(integer) + (fraction ? '.' + fraction : '') }
}

/** 금액 표시. 음수는 회계 관례대로 (25)로 적는다. 숫자가 아니면 원문을 그대로 보인다. */
export function formatAmount(value: string | null | undefined): string {
  if (value == null || value === '') return EMPTY
  const parsed = parts(value)
  if (!parsed) return value
  return parsed.negative ? `(${parsed.body})` : parsed.body
}

/** 차이 표시. 부호가 뜻이므로 항상 +/− 를 붙인다. */
export function formatDelta(value: string | null | undefined): string {
  if (value == null || value === '') return EMPTY
  const parsed = parts(value)
  if (!parsed) return value
  if (/^[0.,]+$/.test(parsed.body)) return '0'
  return (parsed.negative ? '−' : '+') + parsed.body
}

export function deltaTone(value: string | null | undefined): 'up' | 'down' | 'flat' {
  const text = formatDelta(value)
  return text.startsWith('+') ? 'up' : text.startsWith('−') ? 'down' : 'flat'
}

/** 0~1 비율 문자열을 백분율로. "0.96" → "96.0%" */
export function formatRate(ratio: string | null | undefined): string {
  if (ratio == null || ratio === '' || Number.isNaN(Number(ratio))) return EMPTY
  const percent = (Number(ratio) * 100).toFixed(1)
  // 다 맞지 않았는데 반올림으로 100.0%가 되면 통과한 것처럼 읽힌다.
  return (percent === '100.0' && Number(ratio) < 1 ? '99.9' : percent) + '%'
}

/** 소수점을 옮긴다. 임계값은 Decimal 문자열이라 부동소수로 곱하지 않는다(0.07 × 100 = 7.000000000000001). */
function shiftDecimal(value: string, places: number): string {
  const [whole, fraction = ''] = value.split('.')
  const point = whole.length + places
  const digits = (point <= 0 ? '0'.repeat(1 - point) : '') + (whole + fraction).padEnd(point, '0')
  const at = Math.max(point, 1)
  const head = digits.slice(0, at).replace(/^0+(?=\d)/, '')
  const tail = digits.slice(at).replace(/0+$/, '')
  return tail ? `${head}.${tail}` : head
}

/** 화면의 백분율 입력을 API의 비율로. "5" → "0.05" (API-GP-03: 증감률 임계는 비율 Decimal 문자열) */
export const percentToRatio = (percent: string): string => shiftDecimal(percent, -2)
/** API의 비율을 화면의 백분율 숫자로. "0.05" → "5" */
export const ratioToPercent = (ratio: string): string => shiftDecimal(ratio, 2)

/** 증감률(0.3 = 30%)을 부호와 함께. "0.3" → "+30.0%", "-0.075" → "−7.5%" */
export function formatDeltaRate(ratio: string | null | undefined): string {
  if (ratio == null || ratio === '' || Number.isNaN(Number(ratio))) return EMPTY
  const percent = Number(ratio) * 100
  const sign = percent > 0 ? '+' : percent < 0 ? '−' : ''
  return `${sign}${Math.abs(percent).toFixed(1)}%`
}

/** "2026-04-01" → "2026-04" */
export function formatMonth(date: string | null | undefined): string {
  return date ? date.slice(0, 7) : EMPTY
}

/** "2026-04-01" → "2026년 4월" */
export function formatMonthLong(date: string | null | undefined): string {
  if (!date) return EMPTY
  return `${date.slice(0, 4)}년 ${Number(date.slice(5, 7))}월`
}

const KST = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Seoul', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })

/** ISO 시각 → "11-08 14:20". 서버가 UTC로 주든 +09:00으로 주든 한국 시간으로 적는다. 시각이 아니면 원문을 그대로 보인다. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return EMPTY
  const at = new Date(iso)
  if (Number.isNaN(at.getTime())) return iso
  const part = Object.fromEntries(KST.formatToParts(at).map((p) => [p.type, p.value]))
  return `${part.month}-${part.day} ${part.hour}:${part.minute}`
}

/** 화면 낭독용 금액. 괄호 음수 "(25)"는 괄호를 읽지 않는 낭독기에서 양수로 들리므로 "음수 25"로 바꾼다. */
export function spokenAmount(text: string): string {
  const match = /^\(([\d,.]+)\)$/.exec(text)
  return match ? `음수 ${match[1]}` : text
}

export function formatDate(iso: string | null | undefined): string {
  return iso ? iso.slice(0, 10) : EMPTY
}

/** 한 덩어리로 읽어야 하는 말(‘계획 174,994,116’, ‘현재 반영’)은 화면 폭이 좁아도 띄어쓰기에서 줄을 바꾸지 않는다 */
export function keepTogether(text: string): string {
  return text.replace(/ /g, '\u00A0')
}

/** 덩어리들을 ‘ · ’로 잇는다. 줄은 덩어리 사이에서만 바뀐다. 빈 덩어리는 뺀다 */
export function joinKept(parts: readonly string[]): string {
  return parts.filter(Boolean).map(keepTogether).join(' · ')
}
