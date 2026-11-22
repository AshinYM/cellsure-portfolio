import { api } from '../api/endpoints'
import { useAsync } from '../app/hooks'
import { useSession } from '../app/session'
import { Async, Empty, Page } from '../components/ui'
import { label } from '../domain/codes'
import { formatDateTime, formatRate } from '../domain/format'

/** 검증 결과(UI-08). 정답 표 대비 비율을 분자·분모와 함께 보인다. 목표 수치는 미정이라 표시하지 않는다. */
export function Validation() {
  const { templates } = useSession()
  const state = useAsync(() => api.validationResults(), [])
  const templateName = (id: string | null) => templates.find((t) => t.template_id === id)?.template_name ?? id ?? '미연결'
  return (
    <Page title="검증 결과" purpose="엑셀을 얼마나 정확히 읽는지, 합성 데이터의 정답 표와 견줘 잰 기록입니다. 비율은 분자·분모와 함께 봅니다.">
      <Async state={state}>
        {(metrics) => (metrics.length === 0 ? <Empty title="측정 기록이 없습니다" /> : (
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr><th>지표</th><th>양식</th><th>데이터셋</th><th className="num">분자</th><th className="num">분모</th><th className="num">비율</th><th>측정 시각</th><th>MLflow 실행</th></tr>
              </thead>
              <tbody>
                {metrics.map((m) => (
                  <tr key={`${m.dataset_id}-${m.metric_name}`}>
                    <th scope="row">{label(m.metric_name)}</th>
                    <td>{templateName(m.template_id)}</td>
                    <td>{m.dataset_id}</td>
                    <td className="num">{m.numerator ?? '—'}</td>
                    <td className="num">{m.denominator ?? '—'}</td>
                    <td className="num strong"><span className="meter" aria-hidden="true" style={{ width: 72 }}><i style={{ width: `${Number(m.ratio ?? 0) * 100}%` }} /></span>{formatRate(m.ratio)}</td>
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
