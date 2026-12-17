import { useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '../../api/axios.js'
import { documentService } from '../../services/documentService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import ChatAnswerMarkdown from '../projects/ChatAnswerMarkdown.jsx'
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

function appendNotes(previous, part) {
  if (!previous) return part
  if (previous.provider !== part.provider || previous.model !== part.model ||
      previous.total_segments !== part.total_segments) {
    throw new Error('summary-changed')
  }
  const sections = [...previous.sections]
  const seen = new Set(sections.flatMap(section => section.entries.map(item => item.text.trim())))
  for (const section of part.sections) {
    const entries = section.entries.filter(item => !seen.has(item.text.trim()))
    if (!entries.length) continue
    const last = sections.at(-1)
    if (last?.heading === section.heading) {
      sections[sections.length - 1] = { ...last, entries: [...last.entries, ...entries] }
    } else {
      sections.push({ ...section, entries })
    }
  }
  const status = part.status === 'partial' || !sections.length ? part.status : 'completed'
  return { ...part, sections, status }
}

export default function DocumentSummary({ document }) {
  const [format, setFormat] = useState('short')
  const [result, setResult] = useState(null)
  const [stage, setStage] = useState("")
  const summaries = useRef(new Map())
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const currentRequest = useRef(null)

  useEffect(() => () => currentRequest.current?.abort(), [])

  function changeFormat(event) {
    currentRequest.current?.abort()
    currentRequest.current = null
    setFormat(event.target.value)
    setLoading(false)
    setResult(summaries.current.get(document.id + event.target.value) ?? null)
    setError('')
  }

  async function generate(event) {
    event.preventDefault()
    if (currentRequest.current) return
    const controller = new AbortController()
    currentRequest.current = controller
    setStage("Reading document pages")
    setLoading(true)
    let summary = result?.status === 'partial' ? result : null
    setResult(summary)
    setError('')
    try {
      do {
        const start = summary?.next_segment ?? 0
        const part = await documentService.summarizeDocument(document.id, format, controller.signal, setStage, start)
        if (controller.signal.aborted) return
        if (part.status === 'partial' && !(part.next_segment > start)) throw new Error('summary-changed')
        summary = appendNotes(summary, part)
        if (summary.status !== 'insufficient_content') summaries.current.set(document.id + format, summary)
        setResult(summary)
        if (summary.status === 'partial') setStage('Preparing the next group of pages')
      } while (summary.status === 'partial' && !controller.signal.aborted)
    } catch (requestError) {
      if (controller.signal.aborted) return
      if (requestError.message === 'summary-changed') {
        summaries.current.delete(document.id + format)
        setResult(null)
        setError('The document or model changed. Generate a fresh summary.')
      } else {
        setError(getErrorMessage(requestError, 'Could not summarize this document.'))
      }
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
        <button className="primary-button" type="submit" disabled={loading}>{result?.status === 'partial' ? 'Resume summary' : result?.status === 'completed' ? 'Regenerate summary' : 'Generate summary'}</button>
        {loading && <button type="button" className="secondary-button" onClick={() => currentRequest.current?.abort()}>Cancel</button>}
      </form>
      {loading && <LoadingSpinner label={stage} />}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {result?.status === 'insufficient_content' && (
        <p role="status" className="text-sm text-muted">The extracted text did not support a summary.</p>
      )}
      {result?.status === 'partial' && (
        <p className="mb-3 text-sm text-muted" role="status">
          {loading ? 'Notes so far' : 'Summary paused'} · {result.next_segment} of {result.total_segments} source segments processed
        </p>
      )}
      {result?.sections.length > 0 && (
        <div role="status" className="space-y-4 text-sm leading-6 text-ink">
          <p className="text-xs text-muted">{result.provider} · {result.model}</p>
          {result.sections.map((section, index) => (
            <div key={index} className="space-y-2">
              {section.heading && <h4 className="font-semibold">{section.heading}</h4>}
              {result.format === 'key_points' ? (
                <ul className="list-disc space-y-2 pl-5">
                  {section.entries.map((entry, entryIndex) => <li key={entryIndex}><SummaryEntry entry={entry} /></li>)}
                </ul>
              ) : result.format === 'short' ? (
                <p>{section.entries.map((entry, entryIndex) => (
                  <span key={entryIndex}><SummaryEntry entry={entry} />{' '}</span>
                ))}</p>
              ) : section.entries.map((entry, entryIndex) => (
                <div key={entryIndex} className="space-y-1">
                  <ChatAnswerMarkdown content={entry.text} />
                  <span className="citation">{entry.page_numbers.length === 1 ? 'Page' : 'Pages'} {entry.page_numbers.join(', ')}</span>
                </div>
              ))}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}
