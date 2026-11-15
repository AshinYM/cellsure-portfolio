import { Link } from 'react-router'
import { api } from '../api/endpoints'
import type { Cell, Ledger, Version } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Banner, Empty, Page } from '../components/ui'
import { VALUE_TYPE } from '../domain/codes'
import { formatAmount, formatMonth } from '../domain/format'

type Example = { ledger: Ledger; version: Version; cell: Cell; account: string; sheetName: string }

/** 미리보기에 넣을 숫자 하나를 실제 승인본에서 고른다. 예시 숫자를 화면에 적어 두지 않기 위해서다. */
async function loadExample(): Promise<Example | null> {
  const ledger = (await api.ledgers()).find((l) => l.current_review_event_id != null)
  if (!ledger) return null
  const { version, parse_run } = await api.baseline(ledger.ledger_id)
  const grid = await api.grid(parse_run.parse_run_id)
  const cell = grid.cells.find((c) => c.cell_value_value_type === VALUE_TYPE.ESTIMATE && c.cell_value_normalized_value != null)
  const row = grid.rows.find((r) => r.data_row_id === cell?.data_row_id)
  const sheet = grid.sheets.find((s) => s.version_sheet_id === row?.version_sheet_id)
  return cell && row && sheet ? { ledger, version, cell, account: row.data_row_account_key ?? '계정 미확정', sheetName: sheet.version_sheet_sheet_name } : null
}

function Conversation({ example }: { example: Example }) {
  const { orgName } = useSession()
  const subject = `${orgName(example.ledger.organization_id)} ${example.account} ${formatMonth(example.cell.cell_value_period_start)} 추정`
  return (
    <div className="chat">
      <nav className="panel" aria-label="대화 목록">
        <h2>대화 목록</h2>
        <ul className="jump"><li><button type="button" aria-current="true"><span className="addr">1</span><span>기준 버전 수치 조회</span></button></li></ul>
      </nav>
      <section className="panel" aria-label="대화">
        <p className="quote ask">{subject}의 기준 버전 값을 알려 줘.</p>
        <p className="answer">{subject}의 기준 버전 값은 <b>{formatAmount(example.cell.cell_value_normalized_value)}</b>{example.cell.cell_value_unit_code}입니다.<sup>[1]</sup></p>
        <p className="muted">
          <Link to={`/baseline?ledger=${example.ledger.ledger_id}`}>[1] {example.ledger.ledger_name} · 승인본 v{example.version.document_version_version_no} · {example.sheetName} {example.cell.cell_value_source_cell}</Link>
        </p>
        <div className="field" style={{ marginTop: 20 }}>
          <label htmlFor="agent-question">질문</label>
          <textarea id="agent-question" disabled aria-describedby="agent-hint" placeholder="승인본 숫자, 두 버전의 차이, 소명과 반려 사유를 물어봅니다" />
          <span className="hint" id="agent-hint">질문 입력은 고도화 단계에서 열립니다. 승인·반려·발송 같은 동작은 대화에서 하지 않습니다.</span>
        </div>
        <button type="button" className="btn primary" disabled>보내기</button>
      </section>
    </div>
  )
}

/** Agent 대화(UI-16, 고도화) 미리보기. 답변을 만들지 않고, 승인본 숫자에 출처 각주가 붙는 화면 구성만 보인다. */
export function Agent() {
  const state = useAsync(loadExample, [])
  return (
    <Page title="Agent 미리보기" purpose="승인된 숫자와 소명 원문을 대화로 묻는 화면의 구성 예시입니다. 답의 숫자마다 출처 셀로 가는 각주가 붙습니다.">
      <Banner tone="info"><span><b>고도화 화면 미리보기입니다.</b> 아직 답변을 만들지 않습니다. 아래 대화는 지금 승인본에서 가져온 숫자로 화면 구성만 보인 것입니다.</span></Banner>
      <Async state={state}>
        {(example) => (example ? <Conversation example={example} /> : <Empty title="승인된 버전이 없어 보여 줄 예시가 없습니다" />)}
      </Async>
    </Page>
  )
}
