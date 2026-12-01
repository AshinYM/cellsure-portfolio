// 리마인드 일수(gap_policy_ping_rules.remind_*_days). BE ReminderRule은 정수 하나 또는 0~60 정수의 중복 없는 목록(최대 7개)을 받는다(CELL-206).

export const MAX_REMINDER_DAY = 60
export const MAX_REMINDER_COUNT = 7

export type ReminderDays = number | number[]
export type ParsedDays = { days: number[] } | { error: string }

/** 입력란 글자(쉼표·공백으로 구분)를 오름차순 정수 목록으로 읽는다. 빈 칸은 빈 목록(그 리마인드 끔)이다. */
export function parseDays(text: string): ParsedDays {
  const trimmed = text.trim()
  if (trimmed === '') return { days: [] }
  const tokens = trimmed.split(/[,，\s]+/)
  const days = tokens.map((token) => (/^\d+$/.test(token) ? Number(token) : NaN))
  if (days.some(Number.isNaN)) return { error: '0 이상의 정수를 쉼표로 구분해 적으세요.' }
  if (days.some((day) => day > MAX_REMINDER_DAY)) return { error: `0~${MAX_REMINDER_DAY}일 사이로 적으세요.` }
  if (new Set(days).size !== days.length) return { error: '같은 일수는 중복해서 적을 수 없습니다.' }
  if (days.length > MAX_REMINDER_COUNT) return { error: `일수는 ${MAX_REMINDER_COUNT}개까지 적을 수 있습니다.` }
  return { days: days.toSorted((a, b) => a - b) }
}

/** 저장 값: 없으면 키를 보내지 않고(undefined), 하나면 기존처럼 정수, 여럿이면 목록이다. */
export function daysToRule(days: number[]): ReminderDays | undefined {
  return days.length === 0 ? undefined : days.length === 1 ? days[0] : days
}

const isDay = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value) && value >= 0 && value <= MAX_REMINDER_DAY

/** 서버 값(정수 하나 또는 목록)을 목록으로 읽는다. 형식이 틀린 값은 BE처럼 쓰지 않는다. */
export function ruleToDays(value: unknown): number[] {
  const items = Array.isArray(value) ? value : value === undefined || value === null ? [] : [value]
  return [...new Set(items.filter(isDay))].toSorted((a, b) => a - b)
}

export const daysToInput = (days: number[]) => days.join(', ')
export const describeDays = (days: number[]) => days.map((day) => `${day}일`).join('·')
