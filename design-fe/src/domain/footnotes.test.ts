import { expect, test } from 'vitest'
import { bodySegments, sourceDocId, splitFootnotes, withoutSourceId } from './footnotes'

test('각주가 없으면 본문만 돌려준다', () => {
  expect(splitFootnotes('ORG-A 4월 계획은 조회 결과입니다.')).toEqual({ body: 'ORG-A 4월 계획은 조회 결과입니다.', sources: [] })
})

test('분석 모듈의 REF 표기 출처 목록을 본문에서 떼어 낸다', () => {
  const reply = [
    '지급수수료 갭은 수수료율 변경 때문입니다 [REF-01].',
    '',
    '## 5. 근거 각주 원문 목록',
    '- **[REF-01]** `doc-7` (2026-04, ORG-A · 지급수수료): 수수료율이 올랐습니다.',
    '- **[REF-02]**[미승인] `doc-9` (2026-04, ORG-A · 광고선전비): 집행 시점이 당겨졌습니다.',
  ].join('\n')

  const parsed = splitFootnotes(reply)

  expect(parsed.body).toBe('지급수수료 갭은 수수료율 변경 때문입니다 [REF-01].')
  expect(parsed.sources).toEqual([
    { label: 'REF-01', text: '`doc-7` (2026-04, ORG-A · 지급수수료): 수수료율이 올랐습니다.' },
    { label: 'REF-02', text: '[미승인] `doc-9` (2026-04, ORG-A · 광고선전비): 집행 시점이 당겨졌습니다.' },
  ])
})

test('[^1]: 형식 각주를 읽는다', () => {
  const parsed = splitFootnotes('합계는 12억원입니다[^1].\n\n[^1]: ORG-A v3 승인본 지급수수료')
  expect(parsed.body).toBe('합계는 12억원입니다[^1].')
  expect(parsed.sources).toEqual([{ label: '1', text: 'ORG-A v3 승인본 지급수수료' }])
})

test('[1] 형식은 본문에 같은 표기가 있을 때만 각주로 본다', () => {
  const withMark = splitFootnotes('금액은 3억원[1]입니다.\n\n출처\n[1] ORG-B 4월 원장')
  expect(withMark.sources).toEqual([{ label: '1', text: 'ORG-B 4월 원장' }])
  expect(withMark.body).toBe('금액은 3억원[1]입니다.')

  const plainList = '진행 순서입니다.\n[1] 업로드\n[2] 검증'
  expect(splitFootnotes(plainList)).toEqual({ body: plainList, sources: [] })
})

test('끝의 점검 문구는 본문에 남기고 각주는 그 앞에서 읽는다', () => {
  const parsed = splitFootnotes('답입니다 [REF-01].\n\n[REF-01] 근거 문장\n\n※ 점검: 숫자 하나를 확인하지 못했습니다.')
  expect(parsed.sources).toEqual([{ label: 'REF-01', text: '근거 문장' }])
  expect(parsed.body).toBe('답입니다 [REF-01].\n\n※ 점검: 숫자 하나를 확인하지 못했습니다.')
})

test('같은 번호가 두 번 나오면 먼저 나온 것만 남긴다', () => {
  const parsed = splitFootnotes('본문[^1]\n\n[^1]: 첫째\n[^1]: 둘째')
  expect(parsed.sources).toEqual([{ label: '1', text: '첫째' }])
})

test('본문 표기는 각주가 있는 번호만 위 첨자 조각으로 나눈다', () => {
  const sources = [{ label: 'REF-01', text: 'a' }, { label: '1', text: 'b' }]
  expect(bodySegments('가 [REF-01] 나[^1] 다 [REF-09]', sources)).toEqual([
    { text: '가 ' }, { cite: 'REF-01' }, { text: ' 나' }, { cite: '1' }, { text: ' 다 [REF-09]' },
  ])
  expect(bodySegments('표기 없음', sources)).toEqual([{ text: '표기 없음' }])
  expect(bodySegments('[REF-01]', [])).toEqual([{ text: '[REF-01]' }])
})

/** 분석 QnA(#715) 출처 형식: DATA 줄이 위, "[DATA] 외 M건", REF 줄이 맨 아래. 승인본은 라벨 없음. */
const ANALYSIS_REPLY = [
  '지급수수료가 늘었습니다 [REF-01].',
  '',
  '출처',
  '[DATA-01] ORG-A · 2026-09 · 지급수수료(5100)',
  '[DATA-02] [미승인] ORG-B · 2026-09 · 판촉비(5200)',
  '[DATA] 외 12건',
  '[REF-01] ORG-A · 2026-09 · 지급수수료(5100) — "수수료율이 올랐습니다." · 근거 ID reason-41-지급 수수료',
].join('\n')

test('분석 QnA의 DATA·REF 출처와 생략 줄을 읽는다', () => {
  const parsed = splitFootnotes(ANALYSIS_REPLY)

  expect(parsed.body).toBe('지급수수료가 늘었습니다 [REF-01].')
  expect(parsed.sources.map((source) => source.label)).toEqual(['DATA-01', 'DATA-02', 'REF-01'])
  expect(parsed.sources[1].text).toBe('[미승인] ORG-B · 2026-09 · 판촉비(5200)')
  expect(parsed.more).toBe('외 12건')
})

test('생략 줄이 없으면 more를 두지 않는다', () => {
  expect(splitFootnotes('본문\n\n출처\n[DATA-01] ORG-A · 2026-09 · 지급수수료(5100)').more).toBeUndefined()
})

test('출처 줄 끝의 근거 ID를 꺼내고, 화면 문구에서는 뗀다', () => {
  const text = 'ORG-A · 2026-09 · 지급수수료(5100) — "수수료율이 올랐습니다." · 근거 ID reason-41-지급 수수료'
  expect(sourceDocId(text)).toBe('reason-41-지급 수수료')
  expect(withoutSourceId(text)).toBe('ORG-A · 2026-09 · 지급수수료(5100) — "수수료율이 올랐습니다."')
  expect(sourceDocId('ORG-A · 2026-09 · 지급수수료(5100)')).toBeNull()
  expect(withoutSourceId('ORG-A · 2026-09')).toBe('ORG-A · 2026-09')
})
