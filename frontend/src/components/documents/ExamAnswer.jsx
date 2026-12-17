import { label } from '../sourceLabel.js'
import { useEffect, useRef, useState } from 'react'
import { getErrorMessage } from '../../api/axios.js'
import { documentService } from '../../services/documentService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import ChatAnswerMarkdown from '../projects/ChatAnswerMarkdown.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'

function WrittenAnswer({ result }) {
  const sources = new Map(result.sources.map((source) => [source.source_id, source]))
  return (
    <div className="space-y-4 text-sm leading-6 text-ink" aria-live="polite">
      <h4 className="font-semibold">{result.marks}-mark answer</h4>
      {result.sections.map((section, index) => (
        <section key={index} className="space-y-1 break-words">
          {section.heading && <h5 className="font-semibold">{section.heading}</h5>}
          <ChatAnswerMarkdown content={section.text} />
          {section.source_ids.map((id) => {
            const source = sources.get(id)
            return (
              <details key={id} className="text-muted">
                <summary className="cursor-pointer rounded text-xs font-semibold text-brand-800">{source.filename} · {label(source)}</summary>
                <p className="pl-4 whitespace-pre-wrap">{source.excerpt}</p>
              </details>
            )
          })}
        </section>
      ))}
    </div>
  )
}

export default function ExamAnswer({ document, marks, onMarksChange }) {
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [stage, setStage] = useState('')
  const [loading, setLoading] = useState(false)
  const request = useRef(null)
  useEffect(() => {
    setResult(null)
    setError('')
    setLoading(false)
    return () => {
      request.current?.abort()
      request.current = null
    }
  }, [marks])

  async function generate(event) {
    event.preventDefault()
    if (!question.trim() || request.current) return
    const controller = new AbortController()
    request.current = controller
    setStage('Finding supporting passages')
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const response = await documentService.generateExamAnswer(document.id, question.trim(), marks, controller.signal, setStage)
      if (!controller.signal.aborted) setResult(response)
    } catch (failure) {
      if (!controller.signal.aborted) {
        setError(failure.code === 'ECONNABORTED' ? 'The exam answer request timed out. Try again.'
          : getErrorMessage(failure, 'Could not generate an exam answer.'))
      }
    } finally {
      if (request.current === controller) {
        request.current = null
        setLoading(false)
      }
    }
  }

  return (
    <section className="mt-4 border-t border-line pt-4" aria-labelledby="exam-answer-heading">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id="exam-answer-heading" className="font-semibold text-ink">Exam answer</h3>
          <p className="mt-1 break-words text-sm text-muted">{document.original_filename}</p>
        </div>
      </div>
      <form onSubmit={generate} className="my-4 space-y-3">
        <label htmlFor="exam-question" className="block text-sm font-medium text-ink">Question</label>
        <textarea id="exam-question" value={question} onChange={(event) => setQuestion(event.target.value)}
          required maxLength={512} rows={3} disabled={loading} placeholder="Enter an exam question" className="text-input resize-y" />
        <div className="flex flex-wrap items-center gap-2">
          <label htmlFor="exam-marks" className="text-sm font-medium text-ink">Marks</label>
          <select id="exam-marks" value={marks} onChange={(event) => onMarksChange(Number(event.target.value))}
            disabled={loading} className="rounded-lg border border-line bg-surface px-3 py-2 text-sm">
            {[2, 5, 10].map((value) => <option key={value}>{value}</option>)}
          </select>
          <button className="primary-button" type="submit" disabled={loading || !question.trim()}>Generate answer</button>
          {loading && <button className="secondary-button" type="button" onClick={() => request.current?.abort()}>Cancel</button>}
        </div>
      </form>
      {loading && <LoadingSpinner label={stage} />}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {result?.status === 'insufficient_content' && <p role="status" className="text-sm text-muted">{result.answer}</p>}
      {result?.status === 'completed' && <WrittenAnswer result={result} />}
    </section>
  )
}
