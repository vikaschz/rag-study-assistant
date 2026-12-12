import { useEffect, useState } from 'react'
import { documentService } from '../../services/documentService.js'

export default function usePageCounts(documents) {
  const [counts, setCounts] = useState({})
  const pending = documents
    .filter(({ id, processing_status: status }) => !(id in counts) && ['completed', 'failed'].includes(status))
    .map(({ id }) => id)
    .join(',')

  useEffect(() => {
    if (!pending) return
    const controller = new AbortController()
    const { signal } = controller
    Promise.all(pending.split(',').map(async (id) => {
      try {
        const { total_pages: count } = await documentService.getPages(id, signal)
        return [id, count]
      } catch {
        return [id, undefined]
      }
    })).then((results) => {
      if (!signal.aborted) setCounts((previous) => ({ ...previous, ...Object.fromEntries(results) }))
    })
    return () => controller.abort()
  }, [pending])

  return counts
}
