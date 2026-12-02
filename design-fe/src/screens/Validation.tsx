import { useId } from 'react'
import { Link } from 'react-router'
import { api } from '../api/endpoints'
import type { Metric } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page } from '../components/ui'
import { label } from '../domain/codes'
import { formatAmount, formatDateTime, formatRate } from '../domain/format'

/** 측정 상태(API-QA-01). 사례 없음·미측정은 비율이 없으니 0%로 보이지 않게 상태로 구분한다. */
const STATUS: Record<string, string> = { measured: '측정', no_case: '사례 없음', unmeasured: '미측정', reference: '참고' }

const DATASET_LABELS: Record<string, string> = {
  S02_연간60: '첨부1 연간 5개 조직 검증 세트',
  S03_첨부2: '첨부2 자회사 검증 세트',
  S03_첨부3: '첨부3 투자비 검증 세트',
  G01_경계1: '경계 월 판별 검증 세트',
}

function datasetDisplayName(datasetId: string): string {
  return DATASET_LABELS[datasetId] ?? datasetId
}

/** 내부 문서 번호·개발 클래스명·영문 enum을 현업이 읽을 수 있는 표현으로 정리한다(G-41). */
function formatNote(note: string | null): string {
  if (!note) return '—'
  return note
    .replace(/D-08 공식 인식률 분모 기준은 첨부1\(OpEx·매출\) 전용이라 unmeasured로 둠\.?\s*/g, '공식 인식률 기준은 첨부1(OpEx·매출) 전용이라 미측정으로 둡니다. ')
    .replace(/참고:\s*BE\s+Attachment\d+Reader\s+후보 칸 기준/g, '참고: 양식 판독 기준')
    .replace(/분모는 2026-11-19 확정\(D-08\),\s*BE 후보 칸 수정 반영 후 재측정 대기\./g, '공식 분모 기준 확정 후 재측정 대기 중입니다.')
    .replace(/\(수정 반영 후 기준,\s*덤프\s*[\d,]+칸에서[^)]*\)/g, '')
    .replace(/BE 후보 칸 수/g, '시스템 후보 칸 수')
    .replace(/,\s*SR-M\d+/g, '')
    .replace(/S02에서 만들지 않은/g, '검증 세트에 포함되지 않은')
    .replace(/BE 보고 인식률과 분모가 달라 수치가 다를 수 있다/g, '제출 화면의 인식률과 분모 기준이 달라 수치가 다를 수 있습니다.')
    .replace(/\bunmeasured\b/g, '미측정')
    .replace(/\bD-08\b/g, '공식 기준')
    .replace(/\bBE\s+Attachment\d+Reader\b/g, '양식 판독기')
    .replace(/\bAttachment\d+Reader\b/g, '양식 판독기')
    .replace(/\s{2,}/g, ' ')
    .trim()
}

const formatCount = (value: number | null | undefined) => (value == null ? '—' : formatAmount(String(value)))

type FileGroup = { key: string; datasetId: string; templateId: string | null; versionId: string | null; history: Metric[] }

const newestFirst = (a: Metric, b: Metric) => b.measured_at.localeCompare(a.measured_at)

/** 측정한 파일(세트 + 문서 버전)별로 묶고, 묶음 안은 최신 측정부터 쌓는다. 묶음 순서도 최근 측정 순이다. */
export function groupByFile(metrics: readonly Metric[]): FileGroup[] {
  const groups = new Map<string, Metric[]>()
  for (const metric of metrics) {
    const key = `${metric.dataset_id}|${metric.document_version_id ?? ''}`
    groups.set(key, [...(groups.get(key) ?? []), metric])
  }
  return [...groups.entries()]
    .map(([key, items]) => {
      const history = items.toSorted(newestFirst)
      return { key, datasetId: history[0].dataset_id, templateId: history[0].template_id, versionId: history[0].document_version_id, history }
    })
    .toSorted((a, b) => newestFirst(a.history[0], b.history[0]))
}

function Ratio({ metric }: { metric: Metric }) {
  if (metric.ratio == null) return <>—</>
  return <><span className="meter" aria-hidden="true" style={{ width: 72 }}><i style={{ width: `${Number(metric.ratio) * 100}%` }} /></span>{formatRate(metric.ratio)}</>
}

function FileHistory({ group, templateName }: { group: FileGroup; templateName: (id: string | null) => string }) {
  const headingId = useId()
  const displayTitle = datasetDisplayName(group.datasetId)
  return (
    <section className="panel validation-file" aria-labelledby={headingId}>
      <header className="validation-file-head">
        <h2 id={headingId}>{displayTitle}</h2>
        <p className="muted">
          <span>{templateName(group.templateId)}</span> · {group.versionId ? <Link to={`/versions/${group.versionId}/recognition`}>측정한 파일 열기</Link> : <span>파일 미연결</span>}
        </p>
      </header>
      <p className="validation-scroll-hint muted">좌우로 스크롤해 상태·설명·측정 시각 열을 확인하세요.</p>
      <div className="table-wrap validation-table-wrap" tabIndex={0} role="region" aria-label={`${displayTitle} 검증 지표`}>
        <table className="data validation-table">
          <colgroup>
            <col className="col-metric" />
            <col className="col-ratio" />
            <col className="col-num" />
            <col className="col-den" />
            <col className="col-status" />
            <col className="col-note" />
            <col className="col-at" />
          </colgroup>
          <thead><tr><th>지표</th><th className="num">비율</th><th className="num">맞은 칸</th><th className="num">전체 칸</th><th>상태</th><th>설명</th><th>측정 시각</th></tr></thead>
          <tbody>
            {group.history.map((m) => (
              <tr key={`${m.metric_name}-${m.measured_at}`}>
                <th scope="row">{label(m.metric_name)}</th>
                <td className="num strong"><Ratio metric={m} /></td>
                <td className="num">{formatCount(m.numerator)}</td>
                <td className="num">{formatCount(m.denominator)}</td>
                <td><span className={m.status === 'measured' ? 'tag ok' : 'tag'}>{STATUS[m.status] ?? m.status}</span></td>
                <td className="muted wrap">{formatNote(m.note)}</td>
                <td>{formatDateTime(m.measured_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

/** 검증 결과(UI-08). 측정한 파일마다 정답 표 대비 비율을 분자·분모와 함께 이력으로 보인다. 목표 수치는 미정이라 표시하지 않는다. */
export function Validation() {
  const { templates } = useSession()
  const state = useAsync(() => api.validationResults(), [])
  const templateName = (id: string | null) => templates.find((t) => t.template_id === id)?.template_name ?? (id ? id : '양식 미연결')
  return (
    <Page
      title="검증 결과"
      purpose="합성 데이터 정답표와 비교한 엑셀 인식 품질 지표입니다. 실제 제출본의 인식 결과는 제출 현황에서 확인할 수 있습니다."
      actions={<Link className="btn" to="/submissions">제출본 인식 결과 보기</Link>}
    >
      <Async state={state}>
        {(metrics) => (metrics.length === 0 ? <Empty title="측정 기록이 없습니다" /> : (
          <div className="validation-files">
            {groupByFile(metrics).map((group) => <FileHistory key={group.key} group={group} templateName={templateName} />)}
          </div>
        ))}
      </Async>
    </Page>
  )
}
