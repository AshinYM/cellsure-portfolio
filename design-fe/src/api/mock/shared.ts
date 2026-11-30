// 테스트 전용 목 서버의 값. 앱은 목을 쓰지 않고 늘 실제 백엔드를 부른다(11/17 PM 결정).

/** 목 서버가 "지금 로그인한 사용자"로 읽는 localStorage 키. 빈 값이면 로그인 전이다. */
export const MOCK_USER_KEY = 'cellsure.mock.user'

/** 목 DB를 이어 가는 sessionStorage 키. 시드 구조가 바뀌면 끝 번호를 올린다. */
export const MOCK_DB_KEY = 'cellsure.mock.db.v2'

/** 목은 파일 내용을 읽지 못해 파일 이름으로 합성 시나리오를 고른다. 빈 파일은 손상 파일로 거절된다. */
export const MOCK_SAMPLES = [
  { name: '합성_확인필요.xlsx', text: '확인 필요 칸이 있는 파일', content: 'x' },
  { name: '합성_정상.xlsx', text: '정상 파일', content: 'x' },
  { name: '합성_손상.xlsx', text: '손상된 파일', content: '' },
] as const
