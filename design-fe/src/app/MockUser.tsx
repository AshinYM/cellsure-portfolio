import { MOCK_USER_KEY, MOCK_USERS } from '../api/mock/shared'

/** 목 사용자로 바꾸고 처음 화면부터 다시 연다. */
export function switchMockUser(userId: string) {
  localStorage.setItem(MOCK_USER_KEY, userId)
  window.location.assign('/')
}

/** 목 서버로 띄웠을 때만 보이는 사용자 전환. 실제 로그인이 붙으면 없어진다. 목 DB는 탭 안에서 이어지므로 역할을 바꿔도 작업이 남는다. */
export function MockUserSwitch({ current }: { current: string }) {
  return (
    <label>
      <span className="muted">목 사용자 전환</span>
      <select value={current} onChange={(event) => switchMockUser(event.target.value)}>
        <option value="">로그인 전</option>
        {MOCK_USERS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
    </label>
  )
}
