import { useState } from 'react'
import { errorMessage } from '../api/client'
import { api } from '../api/endpoints'
import { saveBlob } from '../app/download'
import { Icon } from './Icon'

export function SourceDownloadButton({ versionId, fileName, className = 'btn' }: {
  versionId: string
  fileName?: string
  className?: string
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const download = async () => {
    setError(null)
    setPending(true)
    try {
      saveBlob(await api.source(versionId), fileName ?? 'source.xlsx')
    } catch (cause) {
      setError(errorMessage(cause))
    } finally {
      setPending(false)
    }
  }

  return <>
    <button type="button" className={className} onClick={download} disabled={pending}><Icon name="download" size={14} />원본 엑셀 내려받기</button>
    {error && <span className="form-error" role="alert">{error}</span>}
  </>
}
