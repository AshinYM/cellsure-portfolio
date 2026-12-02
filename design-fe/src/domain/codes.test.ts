import { expect, test } from 'vitest'
import { readFileSync } from 'node:fs'
import { issueKindLabel, label, NOTIFICATION_KIND, RESPONSIBILITY } from './codes'

test('서버의 PLANNER 역할을 경영기획으로 표시하고 나머지 역할 코드를 유지한다', () => {
  expect(label('PLANNER')).toBe('경영기획')
  expect(label('ORG_MEMBER')).toBe('조직 담당자')
  expect(label('UNASSIGNED')).toBe('역할 미지정')
})

test('확인 필요 칸의 유형은 아는 값이면 종류를, 처음 보는 값이면 코드 대신 "확인 필요"를 적는다', () => {
  expect(issueKindLabel('CODE_TYPO')).toBe('값')
  // 서버가 유형을 늘려도(CELL-90) 영문 코드가 화면에 나오지 않는다. 문구는 detail.message가 맡는다.
  expect(issueKindLabel('SOME_FUTURE_CODE')).toBe('확인 필요')
})

// be/.../parse/model/ParseWarningCode.java 상수 16종. BE가 늘리면 아래 대조 시험이 실패하니 여기와 codes.ts를 함께 고친다(FE 시험을 돌릴 때만 잡힌다. BE만 바꾼 PR은 frontend.yml이 돌지 않는다).
const BE_PARSE_WARNING_CODES = [
  'SHEET_MISSING', 'HEADER_UNREADABLE', 'CODE_NOT_FOUND', 'CODE_LEVEL_MISMATCH', 'CODE_TYPO', 'BOUNDARY_MISMATCH', 'BOUNDARY_UNKNOWN', 'ORGANIZATION_NOT_FOUND',
  'DUPLICATE_ROW_KEY', 'VALUE_NOT_NUMERIC', 'VALUE_UNDECIDED', 'OUTSIDE_INPUT_CELL', 'SUM_MISMATCH', 'LOOKUP_PARTIAL_NA', 'CONFIRMED_VALUE_CHANGED',
  'SCALE_OUTLIER',
]

test.each(BE_PARSE_WARNING_CODES)('BE ParseWarningCode %s는 "확인 필요" 대신 구체 유형 표기를 가진다', (code) => {
  expect(issueKindLabel(code)).not.toBe('확인 필요')
})

test('반려 알림 종류는 BE NotificationKind의 REJECTED를 쓴다', () => {
  expect(NOTIFICATION_KIND.REJECTED).toBe('REJECTED')
  expect(label(NOTIFICATION_KIND.REJECTED)).toBe('반려 알림')
  expect(label('PING')).toBe('Ping')
  expect(label('REMINDER')).toBe('리마인드')
})

test('책임 부는 BE MemberResponsibility의 BACKUP이며 SECONDARY를 보내지 않는다', () => {
  expect(Object.values(RESPONSIBILITY)).toEqual(['PRIMARY', 'BACKUP'])
  expect(label('BACKUP')).toBe('책임 부')
})

// Vite의 ?raw 가져오기는 design-fe 밖 파일을 막아서(Denied ID) Node로 직접 읽는다. 경로는 이 파일 위치 기준이라 어느 폴더에서 실행해도 같다.
const PARSE_WARNING_CODE_JAVA = `${import.meta.dirname}/../../../be/cellsure/src/main/java/com/g1_3/cellsure/domain/parse/model/ParseWarningCode.java`

test('FE 목록이 BE ParseWarningCode enum 상수와 이름·개수까지 같다', () => {
  const parseWarningCodeSource = readFileSync(PARSE_WARNING_CODE_JAVA, 'utf8')
  const enumBody = parseWarningCodeSource.slice(parseWarningCodeSource.indexOf('enum ParseWarningCode'))
  const beCodes = [...enumBody.matchAll(/^\s{4}([A-Z][A-Z_]+)\s*[,;]?\s*$/gm)].map((match) => match[1])

  expect(beCodes.length).toBeGreaterThan(0)
  expect([...BE_PARSE_WARNING_CODES].sort()).toEqual([...beCodes].sort())
})
