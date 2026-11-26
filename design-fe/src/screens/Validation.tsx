import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page } from '../components/ui'
import { label } from '../domain/codes'
import { formatDateTime, formatRate } from '../domain/format'

/** 측정 상태(API-QA-01). 사례 없음·미측정은 비율이 없으니 0%로 보이지 않게 상태로 구분한다. */
const STATUS: Record<string, string> = { measured: '측정', no_case: '사례 없음', unmeasured: '미측정', reference: '참고' }

/** 검증 결과(UI-08). 정답 표 대비 비율을 분자·분모와 함께 보인다. 목표 수치는 미정이라 표시하지 않는다. */
export function Validation() {
  const { templates } = useSession()
  const state = useAsync(() => api.validationResults(), [])
  const templateName = (id: string | null) => templates.find((t) => t.template_id === id)?.template_name ?? id ?? '미연결'
  return (
    <Page title="검증 결과" purpose="합성 데이터 정답표와 비교한 인식률과 검증 건수입니다.">
      <Async state={state}>
        {(metrics) => (metrics.length === 0 ? <Empty title="측정 기록이 없습니다" /> : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr><th>지표</th><th>양식</th><th>데이터셋</th><th className="num">분자</th><th className="num">분모</th><th className="num">비율</th><th>상태</th><th>설명</th><th>측정 시각</th><th>MLflow 실행</th></tr>
              </thead>
              <tbody>
                {metrics.map((m) => (
                  <tr key={`${m.dataset_id}-${m.metric_name}`}>
                    <th scope="row">{label(m.metric_name)}</th>
                    <td>{templateName(m.template_id)}</td>
                    <td>{m.dataset_id}</td>
                    <td className="num">{m.numerator ?? '—'}</td>
                    <td className="num">{m.denominator ?? '—'}</td>
                    <td className="num strong">{m.ratio == null ? '—' : <><span className="meter" aria-hidden="true" style={{ width: 72 }}><i style={{ width: `${Number(m.ratio) * 100}%` }} /></span>{formatRate(m.ratio)}</>}</td>
                    <td>{STATUS[m.status] ?? m.status}</td>
                    <td className="muted wrap">{m.note ?? '—'}</td>
                    <td>{formatDateTime(m.measured_at)}</td>
                    <td className="mono">{m.mlflow_run_id ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </Async>
    </Page>
  )
}
