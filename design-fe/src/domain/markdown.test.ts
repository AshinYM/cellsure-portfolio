import { describe, expect, test } from 'vitest'
import { parseBlocks, parseInline } from './markdown'

describe('Agent 답의 마크다운 읽기', () => {
  test('굵게 표기(**·__)를 굵은 조각으로 나누고 기호는 지운다', () => {
    expect(parseInline('지급수수료는 **12억원**이고 __전월 대비 증가__입니다')).toEqual([
      { text: '지급수수료는 ' }, { text: '12억원', bold: true }, { text: '이고 ' }, { text: '전월 대비 증가', bold: true }, { text: '입니다' },
    ])
  })

  test('짝이 맞지 않는 별표는 글자 그대로 둔다', () => {
    expect(parseInline('2 ** 3과 * 표시')).toEqual([{ text: '2 ** 3과 * 표시' }])
  })

  test('제목·문단·목록을 블록으로 나누고 이어진 줄은 한 문단으로 묶는다', () => {
    const text = ['## 한 줄 요약', '이번 회차 영업이익은 계획보다 낮습니다.', '원인은 두 가지입니다.', '', '- 지급수수료 증가', '- 광고선전비 집행 당김', '', '1. 소명 확인', '2) 보완 요청'].join('\n')
    expect(parseBlocks(text)).toEqual([
      { kind: 'heading', text: '한 줄 요약' },
      { kind: 'paragraph', text: '이번 회차 영업이익은 계획보다 낮습니다.\n원인은 두 가지입니다.' },
      { kind: 'list', ordered: false, items: ['지급수수료 증가', '광고선전비 집행 당김'] },
      { kind: 'list', ordered: true, items: ['소명 확인', '보완 요청'] },
    ])
  })

  test('표는 머리글·구분선·행을 읽고 숫자 열을 표시한다', () => {
    const text = ['단위: 천원', '| 계정 | 계획 | 실적 | 차이 |', '|---|---:|---:|---:|', '| 지급수수료 | 1,000 | 1,200 | △200 |', '| 광고선전비 | 500 | 450 | 50 |'].join('\n')
    expect(parseBlocks(text)).toEqual([
      { kind: 'paragraph', text: '단위: 천원' },
      { kind: 'table', header: ['계정', '계획', '실적', '차이'], rows: [['지급수수료', '1,000', '1,200', '△200'], ['광고선전비', '500', '450', '50']], numeric: [false, true, true, true] },
    ])
  })

  test('구분선은 지우고, 표처럼 보여도 구분선 줄이 없으면 문단으로 둔다', () => {
    expect(parseBlocks('앞 문단\n\n---\n\n| 그냥 | 글 |')).toEqual([
      { kind: 'paragraph', text: '앞 문단' },
      { kind: 'paragraph', text: '| 그냥 | 글 |' },
    ])
  })

  test('숫자는 고치거나 계산하지 않고 원문 그대로 둔다', () => {
    const [table] = parseBlocks('| 계정 | 금액 |\n| --- | --- |\n| 수수료 | -1,234.5 |')
    expect(table).toMatchObject({ rows: [['수수료', '-1,234.5']] })
  })
})
