import { label, splitSource } from '../sourceLabel.js'
import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { getErrorMessage } from '../../api/axios.js'
import { documentService } from '../../services/documentService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'

export default function SourcePage({ source, onClose }) {
  const highlight = useRef(null)
  const dialog = useRef(null)
  const [page, setPage] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const element = dialog.current
    element.showModal()
    return () => element.close()
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    documentService.getPages(source.document_id, controller.signal)
      .then(({ pages }) => {
        if (!controller.signal.aborted) setPage(pages.find((item) => item.page_number === source.page_number))
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(getErrorMessage(failure, 'Could not open the source page.'))
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [source])

  const [before, match, after] = splitSource(page?.content || '', source)
  useEffect(() => {
    highlight.current?.scrollIntoView({ block: 'center' })
  }, [page, loading])

  return (
    <dialog ref={dialog} aria-labelledby="source-page-title" onCancel={onClose} className="surface m-auto max-h-[85dvh] w-[calc(100%-2rem)] max-w-2xl overflow-y-auto px-5 py-4 backdrop:bg-slate-950/35">
      <header className="mb-4 flex items-start justify-between gap-3 border-b border-line pb-3">
        <div className="min-w-0">
          <h2 id="source-page-title" className="break-words font-semibold text-ink">{source.filename}</h2>
          <p className="mt-1 text-sm text-muted">{label(source)} · Extracted text</p>
        </div>
        <button type="button" autoFocus aria-label="Close source page" onClick={onClose} className="icon-button"><X size={18} /></button>
      </header>
      {loading && <LoadingSpinner label="Loading source page" />}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {!loading && !error && (
        <p className="whitespace-pre-wrap break-words text-sm leading-7 text-ink">{page?.content ? <>{before}{match && <mark ref={highlight}>{match}</mark>}{after}</> : 'There is no extracted text for this page.'}</p>
      )}
    </dialog>
  )
}
