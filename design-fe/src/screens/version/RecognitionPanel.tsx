import { Link } from 'react-router'
import { useSession } from '../../app/session'
import { issueKindLabel } from '../../domain/codes'
import type { VersionData } from './useVersionData'
import type { Jump } from './VersionWorkspace'

type Props = {
  data: VersionData
  active: string | null
  onJump: Jump
}

/** 인식 결과의 오른쪽: 확인 필요 칸 목록과 다음 단계. */
export function RecognitionPanel({ data, active, onJump }: Props) {
  const { isPlanning } = useSession()
  const { recognition, grid, gapView, lineage } = data
  const { version, issues } = recognition
  const sheetName = (sheetId: string | null) => grid.sheets.find((s) => s.version_sheet_id === sheetId)?.version_sheet_sheet_name ?? '파일'
  return (
    <>
      <section className="section">
        <h2>확인 필요 칸<small>{issues.length}칸 · 누르면 격자에서 그 칸으로 갑니다</small></h2>
        {issues.length === 0 ? (
          <p className="muted">확인 필요 칸이 없습니다.</p>
        ) : (
          <ul className="jump">
            {issues.map((issue) => {
              const address = issue.parse_issue_source_range
              const message = String((issue.parse_issue_detail as { message?: string }).message ?? '')
              return (
                <li key={issue.parse_issue_id}>
                  <button type="button" aria-current={address != null && address === active} disabled={!address || !issue.version_sheet_id} onClick={() => address && issue.version_sheet_id && onJump(issue.version_sheet_id, address)}>
                    <span className="addr">{address ?? '—'}</span>
                    <span>{message}<br /><small>{sheetName(issue.version_sheet_id)}</small></span>
                    <span className="tag">{issueKindLabel(issue.parse_issue_issue_type)}</span>
                  </button>
                </li>
              )
            })}
          </ul>
        )}
      </section>
      <section className="section">
        <h2>다음 단계</h2>
        {gapView ? (
          <div className="row-actions">
            <Link className="btn primary" to={`/versions/${version.document_version_id}/gaps`}>{isPlanning ? '검토·승인으로' : '갭 확인·소명으로'}</Link>
            <Link className="btn" to={`/ledgers/${lineage.ledger.ledger_id}`}>원장·계보 보기</Link>
          </div>
        ) : (
          <>
            <p className="muted" style={{ marginBottom: 8 }}>이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</p>
            <Link className="btn" to={`/ledgers/${lineage.ledger.ledger_id}`}>원장·계보로 돌아가기</Link>
          </>
        )}
      </section>
    </>
  )
}
