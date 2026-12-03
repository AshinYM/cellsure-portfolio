import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'
import { clearSourceFileCache } from '../screens/agent/sourceFile'

afterEach(() => {
  cleanup()
  localStorage.clear()
  sessionStorage.clear()
  clearSourceFileCache() // 시험마다 목 서버가 새로 떠서 같은 ID가 다른 파일을 가리킬 수 있다
})
