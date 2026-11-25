import { Fragment, useId } from 'react'
import type { AgentAnswer } from '../../api/agent'
import { label } from '../../domain/codes'

function Answer({ parts }: { parts: AgentAnswer }) {
  const id = useId()
  const sources = parts.filter((part) => typeof part !== 'string')
  let sourceNumber = 0
  return (
    <section aria-labelledby={`${id}-answer`}>
      <h3 id={`${id}-answer`}>답변</h3>
      <p>{parts.map((part, index) => {
        if (typeof part === 'string') return part
        sourceNumber += 1
        return (
          <Fragment key={index}>
            {part.amount}천원<sup><a href={`#${id}-${sourceNumber}`} aria-label={`숫자 출처 ${sourceNumber}`}>[{sourceNumber}]</a></sup>
          </Fragment>
        )
      })}</p>
      {sources.length > 0 && (
        <ol className="amount-note" aria-label="DB 조회 출처">
          {sources.map((source, index) => (
            <li key={index} id={`${id}-${index + 1}`} tabIndex={-1}>
              {source.org_name} · {source.account_code} · {source.year_month} · {label(source.value_type)}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

export function AgentChat({ answer }: { answer?: AgentAnswer }) {
  return (
    <section className="home-section agent-chat" aria-labelledby="agent-chat">
      <header className="home-section-head">
        <h2 id="agent-chat">에이전트 대화</h2>
        <span className="status">대화 서비스 연결 대기</span>
      </header>
      <p className="amount-note">답변의 숫자는 정규화 DB 조회 결과에서 가져오며, 각주에서 조회 근거를 확인할 수 있습니다.</p>
      {answer ? <Answer parts={answer} /> : (
        <div className="agent-messages"><p className="amount-note">아직 주고받은 메시지가 없습니다.</p></div>
      )}
      <div className="agent-composer">
        <label htmlFor="agent-question">질문</label>
        <textarea id="agent-question" rows={3} aria-describedby="agent-connection" disabled />
        <p id="agent-connection" className="amount-note">대화 서비스 연결 후 질문할 수 있습니다.</p>
        <button type="button" className="btn primary" aria-describedby="agent-connection" disabled>질문 보내기</button>
      </div>
    </section>
  )
}
