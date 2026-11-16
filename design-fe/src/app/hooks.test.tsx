import { act, renderHook, waitFor } from '@testing-library/react'
import { expect, test } from 'vitest'
import { useAsync } from './hooks'

const deferred = <T,>() => {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((yes, no) => { resolve = yes; reject = no })
  return { promise, resolve, reject }
}

test('조건이 바뀌면 이전 결과를 새 조건의 결과처럼 보이지 않는다', async () => {
  const pending = deferred<string>()
  const { result, rerender } = renderHook(({ id }) => useAsync(() => (id === 'a' ? Promise.resolve('A의 값') : pending.promise), [id]), { initialProps: { id: 'a' } })
  await waitFor(() => expect(result.current.data).toBe('A의 값'))

  rerender({ id: 'b' })
  expect(result.current.data).toBeUndefined()
  expect(result.current.loading).toBe(true)

  await act(async () => pending.resolve('B의 값'))
  expect(result.current.data).toBe('B의 값')
})

test('같은 조건을 다시 불러오는 동안에는 이전 결과를 그대로 보인다', async () => {
  const second = deferred<string>()
  let calls = 0
  const { result } = renderHook(() => useAsync(() => (++calls === 1 ? Promise.resolve('처음') : second.promise), []))
  await waitFor(() => expect(result.current.data).toBe('처음'))

  act(() => result.current.reload())
  expect(result.current.data).toBe('처음')
  expect(result.current.loading).toBe(true)

  await act(async () => second.resolve('다시'))
  expect(result.current.data).toBe('다시')
})

test('다시 불러오기가 실패하면 이전 결과를 지우지 않고 오류를 함께 알린다', async () => {
  let calls = 0
  const { result } = renderHook(() => useAsync(() => (++calls === 1 ? Promise.resolve('처음') : Promise.reject(new Error('끊김'))), []))
  await waitFor(() => expect(result.current.data).toBe('처음'))

  act(() => result.current.reload())
  await waitFor(() => expect(result.current.error).toBeInstanceOf(Error))

  expect(result.current.data).toBe('처음')
  expect(result.current.loading).toBe(false)
})
