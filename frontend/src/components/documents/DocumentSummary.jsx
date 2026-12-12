import { useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '../../api/axios.js'
import { documentService } from '../../services/documentService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'

function SummaryEntry({ entry }) {
  const pages = entry.page_numbers
  return (
    <>
      <span className="whitespace-pre-wrap break-words">{entry.text}</span>
      <span className="citation ml-2">
        {pages.length === 1 ? 'Page' : 'Pages'} {pages.join(', ')}
      </span>
    </>
  )
}

export default function DocumentSummary({ document }) {
  const [format, setFormat] = useState('short')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const currentRequest = useRef(null)

  useEffect(() => () => currentRequest.current?.abort(), [])

  function changeFormat(event) {
    currentRequest.current?.abort()
    currentRequest.current = null
    setFormat(event.target.value)
    setLoading(false)
    setResult(null)
    setError('')
  }

  async function generate(event) {
    event.preventDefault()
    if (currentRequest.current) return
    const controller = new AbortController()
    currentRequest.current = controller
    setLoading(true)
    setResult(null)
    setError('')
    try {
      const summary = await documentService.summarizeDocument(document.id, format, controller.signal)
      if (!controller.signal.aborted) setResult(summary)
    } catch (requestError) {
      if (!controller.signal.aborted) setError(getErrorMessage(requestError, 'Could not summarize this document.'))
    } finally {
      if (currentRequest.current === controller) {
        currentRequest.current = null
        setLoading(false)
      }
    }
  }

  return (
    <section className="mt-4 border-t border-line pt-4" aria-labelledby="document-summary-heading">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id="document-summary-heading" className="font-semibold text-ink">Document summary</h3>
          <p className="mt-1 break-words text-sm text-muted">{document.original_filename}</p>
        </div>
      </div>
      <form onSubmit={generate} className="my-4 flex flex-wrap items-center gap-2">
        <label htmlFor="summary-format" className="text-sm font-medium text-ink">Format</label>
        <select id="summary-format" value={format} onChange={changeFormat} className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
          <option value="short">Short</option>
          <option value="detailed">Detailed</option>
          <option value="key_points">Key Points</option>
        </select>
        <button className="primary-button" type="submit" disabled={loading}>Generate summary</button>
      </form>
      {loading && <LoadingSpinner label="Generating summary" />}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {result?.status === 'insufficient_content' && (
        <p role="status" className="text-sm text-muted">The extracted text did not support a summary.</p>
      )}
      {result?.status === 'completed' && (
        <div role="status" className="space-y-4 text-sm leading-6 text-ink">
          {result.sections.map((section, index) => (
            <div key={section.heading ?? index} className="space-y-2">
              {section.heading && <h4 className="font-semibold">{section.heading}</h4>}
              {result.format === 'key_points' ? (
                <ul className="list-disc space-y-2 pl-5">
                  {section.entries.map((entry, entryIndex) => <li key={entryIndex}><SummaryEntry entry={entry} /></li>)}
                </ul>
              ) : section.entries.map((entry, entryIndex) => <p key={entryIndex}><SummaryEntry entry={entry} /></p>)}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
