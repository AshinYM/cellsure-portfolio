import { useState } from 'react'
import { Page } from '../components/ui'
import { AgentChat } from './agent/AgentChat'
import { AgentPendingActions } from './agent/AgentPendingActions'

function PingPongStatus() {
  return (
    <section className="agent-status" aria-labelledby="agent-status-title">
      <header className="home-section-head">
        <h2 id="agent-status-title">Ping-Pong 현황</h2>
        <span className="status">A2A 연결 대기</span>
      </header>
      <div className="agent-workspace">
        <section className="home-section" aria-labelledby="agent-activity-title">
          <header className="home-section-head"><h3 id="agent-activity-title">최근 요청·응답</h3></header>
          <p className="amount-note">A2A 서비스가 연결되면 요청과 응답이 표시됩니다.</p>
        </section>
        <AgentPendingActions />
      </div>
    </section>
  )
}

export function AgentWorkspace() {
  const [view, setView] = useState<'status' | 'chat'>('status')
  return (
    <Page title="Agent">
      <div className="agent-workspace">
        <div className="agent-views" role="group" aria-label="Agent 화면">
          <button type="button" className={view === 'status' ? 'btn tonal' : 'btn'} aria-pressed={view === 'status'} onClick={() => setView('status')}>Ping-Pong 현황</button>
          <button type="button" className={view === 'chat' ? 'btn tonal' : 'btn'} aria-pressed={view === 'chat'} onClick={() => setView('chat')}>에이전트 대화</button>
        </div>
        {view === 'status' ? <PingPongStatus /> : <AgentChat />}
      </div>
    </Page>
  )
}
