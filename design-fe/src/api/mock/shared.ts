// 목 서버와 화면 틀이 함께 쓰는 값. 화면이 목 서버 본체(server.ts)를 가져오면 운영 번들에 섞이므로 여기에 따로 둔다.

/** 목 서버가 "지금 로그인한 사용자"로 읽는 localStorage 키. 빈 값이면 로그인 전이다. */
export const MOCK_USER_KEY = 'cellsure.mock.user'

/** 목 DB를 탭 안에서 이어 가는 sessionStorage 키. 시드 구조가 바뀌면 끝 번호를 올린다. */
/** 목에서 "Google로 로그인"을 누르면 들어가는 사용자 */
export const MOCK_SIGN_IN_USER = 'u-p1'
export const MOCK_DB_KEY = 'cellsure.mock.db.v1'

export const MOCK_USERS: ReadonlyArray<readonly [id: string, name: string]> = [
  ['u-p1', '경영기획 담당자1'],
  ['u-p2', '경영기획 담당자2'],
  ['u-a1', '담당자A1 (ORG-A)'],
  ['u-b1', '담당자B1 (ORG-B)'],
  ['u-n1', '신규 사용자1 (역할 미지정)'],
]

/** 목은 파일 내용을 읽지 못해 파일 이름으로 합성 시나리오를 고른다. 빈 파일은 손상 파일로 거절된다. */
export const MOCK_SAMPLES = [
  { name: '합성_확인필요.xlsx', text: '확인 필요 칸이 있는 파일', content: 'x' },
  { name: '합성_정상.xlsx', text: '정상 파일', content: 'x' },
  { name: '합성_손상.xlsx', text: '손상된 파일', content: '' },
] as const
