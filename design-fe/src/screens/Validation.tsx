import { useId } from 'react'
import { Link } from 'react-router'
import { api } from '../api/endpoints'
import type { Metric } from '../api/schema'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page } from '../components/ui'
import { label } from '../domain/codes'
import { formatDateTime, formatRate } from '../domain/format'

/** 측정 상태(API-QA-01). 사례 없음·미측정은 비율이 없으니 0%로 보이지 않게 상태로 구분한다. */
const STATUS: Record<string, string> = { measured: '측정', no_case: '사례 없음', unmeasured: '미측정', reference: '참고' }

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
  return (
    <section className="panel validation-file" aria-labelledby={headingId}>
      <header className="validation-file-head">
        <h2 id={headingId}>{group.datasetId}</h2>
        <p className="muted">
          <span>{templateName(group.templateId)}</span> · {group.versionId ? <Link to={`/versions/${group.versionId}/recognition`}>측정한 파일 열기</Link> : <span>파일 미연결</span>}
        </p>
      </header>
      <div className="table-wrap">
        <table className="data">
          <thead><tr><th>지표</th><th className="num">비율</th><th className="num">분자</th><th className="num">분모</th><th>상태</th><th>설명</th><th>측정 시각</th></tr></thead>
          <tbody>
            {group.history.map((m) => (
              <tr key={`${m.metric_name}-${m.measured_at}`}>
                <th scope="row">{label(m.metric_name)}</th>
                <td className="num strong"><Ratio metric={m} /></td>
                <td className="num">{m.numerator ?? '—'}</td>
                <td className="num">{m.denominator ?? '—'}</td>
                <td>{STATUS[m.status] ?? m.status}</td>
                <td className="muted wrap">{m.note ?? '—'}</td>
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
    <Page title="검증 결과" purpose="합성 데이터 정답표와 비교한 인식률과 검증 건수입니다. 측정한 파일마다 이력으로 모았습니다.">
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
