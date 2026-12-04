import { issueKindLabel } from '../../domain/codes'
import type { VersionData } from './useVersionData'
import type { Jump } from './types'

type Props = {
  data: VersionData
  active: string | null
  onJump: Jump
}

type Issue = VersionData['recognition']['issues'][number]

/** 문장 속 네 자리 이상 정수에 쉼표를 넣어 격자 표기(278,100)와 맞춘다(QA #23). 소수·주소(T11)·연월(2026-01)은 건드리지 않는다. */
export function withThousands(text: string): string {
  return text.replace(/(?<![\w.,\-/])-?\d{4,}(?![\w\-/]|\.\d)/g, (digits) => Number(digits).toLocaleString('ko-KR'))
}

function messageOf(issue: Issue): string {
  return withThousands(String((issue.parse_issue_detail as { message?: string }).message ?? ''))
}

/** 시트별로 묶는다. 시트가 없는 줄(파일 전체 경고)은 ‘파일’ 묶음으로 맨 앞에 둔다. */
function bySheet(issues: readonly Issue[], sheetName: (id: string | null) => string): { name: string; issues: Issue[] }[] {
  const groups = new Map<string, Issue[]>()
  for (const issue of issues) {
    const name = sheetName(issue.version_sheet_id)
    groups.set(name, [...(groups.get(name) ?? []), issue])
  }
  return [...groups].map(([name, items]) => ({ name, issues: items }))
}

function IssueRow({ issue, active, onJump }: { issue: Issue; active: string | null; onJump: Jump }) {
  const address = issue.parse_issue_source_range
  const sheetId = issue.version_sheet_id
  const body = <>
    <span className="addr">{address ? `셀 ${address}` : '파일'}</span>
    <span>{messageOf(issue)}</span>
    <span className="tag">{issueKindLabel(issue.parse_issue_issue_type)}</span>
  </>
  if (!address || !sheetId) return <li><div className="jump-static">{body}</div></li>
  return (
    <li>
      <button type="button" aria-current={address === active} onClick={() => onJump(sheetId, address)}>
        {body}<span className="jump-go" aria-hidden="true">›</span>
      </button>
    </li>
  )
}

/** 인식 결과의 오른쪽: 확인 필요 칸 목록. 다음 단계 버튼은 머리 영역에 둔다(QA #22). */
export function RecognitionPanel({ data, active, onJump }: Props) {
  const { recognition, grid, gapView } = data
  const { issues } = recognition
  const sheetName = (sheetId: string | null) => grid.sheets.find((s) => s.version_sheet_id === sheetId)?.version_sheet_sheet_name ?? '파일'
  return (
    <section className="section" aria-label="확인 필요 칸">
      <h2>확인 필요 칸<small>{issues.length}칸 · 줄을 누르면 그 칸으로 이동</small></h2>
      {issues.length === 0 ? (
        <p className="muted">확인 필요 칸이 없습니다.</p>
      ) : bySheet(issues, sheetName).map((group) => (
        <div key={group.name} role="group" aria-label={group.name} className="jump-group">
          <h3>{group.name}<small>{group.issues.length}칸</small></h3>
          <ul className="jump">
            {group.issues.map((issue) => <IssueRow key={issue.parse_issue_id} issue={issue} active={active} onJump={onJump} />)}
          </ul>
        </div>
      ))}
      {gapView == null && <p className="muted">이 양식은 인식 결과까지만 다룹니다. 갭·소명·검토 흐름이 없습니다.</p>}
    </section>
  )
}
