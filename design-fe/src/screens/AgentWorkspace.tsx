import { useState } from 'react'
import { Page } from '../components/ui'
import { Stat, Stats } from '../components/viz'

function PingPongStatus() {
  return (
    <section className="agent-status" aria-labelledby="agent-status-title">
      <header className="home-section-head">
        <h2 id="agent-status-title">Ping-Pong 현황</h2>
        <span className="status">A2A 연결 대기</span>
      </header>
      <Stats>
        <Stat label="응답 대기" value="—" />
        <Stat label="사람 확인 대기" value="—" />
        <Stat label="실패" value="—" />
      </Stats>
      <div className="home-section">
        <header className="home-section-head"><h3 id="agent-activity-title">최근 요청·응답</h3></header>
        <div className="table-wrap">
          <table className="data" aria-labelledby="agent-activity-title">
            <thead><tr>
              <th scope="col">요청 에이전트</th>
              <th scope="col">응답 에이전트</th>
              <th scope="col">상태</th>
              <th scope="col">마지막 활동</th>
            </tr></thead>
            <tbody><tr><td colSpan={4}>A2A 서비스가 연결되면 요청과 응답이 표시됩니다.</td></tr></tbody>
          </table>
        </div>
      </div>
    </section>
  )
}

export function AgentWorkspace() {
  const [view, setView] = useState<'status' | 'chat'>('status')
  const [question, setQuestion] = useState('')
  return (
    <Page title="Agent">
      <div className="agent-workspace">
        <div className="agent-views" role="group" aria-label="Agent 화면">
          <button type="button" className={view === 'status' ? 'btn tonal' : 'btn'} aria-pressed={view === 'status'} onClick={() => setView('status')}>Ping-Pong 현황</button>
          <button type="button" className={view === 'chat' ? 'btn tonal' : 'btn'} aria-pressed={view === 'chat'} onClick={() => setView('chat')}>에이전트 대화</button>
        </div>
        {view === 'status' ? (
          <PingPongStatus />
        ) : (
          <section className="home-section agent-chat" aria-labelledby="agent-chat">
            <header className="home-section-head"><h2 id="agent-chat">에이전트 대화</h2></header>
            <div className="agent-messages">
              <p className="amount-note">아직 주고받은 메시지가 없습니다.</p>
            </div>
            <div className="agent-composer">
              <label htmlFor="agent-question">질문</label>
              <textarea id="agent-question" rows={3} value={question} onChange={(event) => setQuestion(event.target.value)} aria-describedby="agent-connection" />
              <p id="agent-connection" className="amount-note">대화 서비스 연결을 준비하고 있습니다.</p>
              <button type="button" className="btn primary" disabled>질문 보내기</button>
            </div>
          </section>
        )}
      </div>
    </Page>
  )
}
