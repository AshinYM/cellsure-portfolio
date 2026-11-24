import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { addReviewEvent } from '../api/mock/db'
import { installMockServer } from '../api/mock/server'
import { REVIEW_ACTION, WORKFLOW } from '../domain/codes'
import { renderApp, versionId } from '../test/app'

const reviewLink = () => screen.findByRole('link', { name: '갭·소명 검토하기' })

test('계보에서 소명 전 버전은 경영기획 검토 단추를 강조하지 않는다', async () => {
  const server = installMockServer()
  const id = versionId(server, 'led-a', 3)
  server.db.reviewEvents = server.db.reviewEvents.filter((e) => !(e.document_version_id === id && e.review_event_action === REVIEW_ACTION.SUBMIT))
  renderApp('/ledgers/led-a', 'u-p1', server)

  expect(await screen.findByText(/소명 전입니다/)).toBeTruthy()
  expect((await reviewLink()).className).not.toContain('primary')
})

test('계보에서 검토 요청한 버전은 경영기획 검토 단추를 강조한다', async () => {
  const server = installMockServer()
  addReviewEvent(server.db, { versionId: versionId(server, 'led-a', 3), action: REVIEW_ACTION.SUBMIT, toStatus: WORKFLOW.PENDING, actorId: 'u-a1', at: '2026-11-08T09:00:00Z' })
  renderApp('/ledgers/led-a', 'u-p1', server)

  const link = await reviewLink()
  await screen.findByText(/검토 큐에 있습니다/)
  expect(link.className).toContain('primary')
})
