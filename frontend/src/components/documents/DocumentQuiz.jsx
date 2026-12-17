import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, Check, CircleHelp, X } from 'lucide-react'
import { getErrorMessage } from '../../api/axios.js'
import { quizService } from '../../services/quizService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'

const STATUS_STYLES = {
  correct: 'border-success-line bg-success-soft text-success-ink',
  incorrect: 'border-danger-line bg-danger-soft text-danger-ink',
  answered: 'border-brand-500 bg-brand-50 text-brand-800',
  unanswered: 'border-line bg-surface text-muted',
}

function questionStatus(result, answer) {
  if (result?.is_correct === true) return 'correct'
  if (result?.is_correct === false && result.selected_option_id) return 'incorrect'
  if (result?.response_text || (!result && answer?.trim())) return 'answered'
  return 'unanswered'
}

function QuestionCard({ question, result, answer, onAnswer, busy, documentId, onOpenPage }) {
  return (
    <div>
      <h3 id="quiz-question" className="break-words text-lg font-semibold leading-snug text-ink sm:text-xl">{question.question}</h3>
      {question.type === 'mcq' ? (
        <fieldset aria-labelledby="quiz-question" className="mt-4 space-y-2.5" disabled={busy || Boolean(result)}>
          {question.options.map((option) => {
            const selected = result ? result.selected_option_id === option.id : answer === option.id
            const correct = result?.correct_option_id === option.id
            const incorrect = result && selected && !correct
            const status = correct ? 'correct' : incorrect ? 'incorrect' : selected ? 'answered' : 'unanswered'
            return (
              <label key={option.id} className={`flex min-w-0 items-start gap-3 rounded-xl border px-3 py-3 text-sm ${result ? '' : 'cursor-pointer hover:border-brand-500 focus-within:ring-2 focus-within:ring-brand-500'} ${STATUS_STYLES[status]}`}>
                {!result && <input type="radio" name={question.id} value={option.id} checked={selected} onChange={() => onAnswer(option.id)} className="sr-only" />}
                <span className="grid size-6 shrink-0 place-items-center rounded-md bg-canvas text-xs font-semibold" aria-hidden="true">{correct ? <Check size={15} /> : incorrect ? <X size={15} /> : option.id}</span>
                <span className="min-w-0 flex-1 self-center break-words">{option.text}{correct && <span className="mt-1 block text-xs font-semibold">Correct answer{selected ? ' · Your answer' : ''}</span>}{incorrect && <span className="mt-1 block text-xs font-semibold">Your answer</span>}</span>
              </label>
            )
          })}
        </fieldset>
      ) : result ? (
        <div className="mt-4 space-y-2 break-words rounded-xl border border-line p-4 text-sm text-ink">
          <p className="whitespace-pre-wrap"><strong>Your answer</strong><br />{result.response_text || 'Unanswered'}</p>
          <p><strong>Reference answer</strong><br />{result.reference_answer}</p>
          {result.key_points.length > 0 && <ul className="list-disc space-y-1 pl-5">{result.key_points.map((point, index) => <li key={index}>{point}</li>)}</ul>}
        </div>
      ) : (
        <textarea aria-labelledby="quiz-question" maxLength={2000} rows={4} value={answer || ''} onChange={(event) => onAnswer(event.target.value)} disabled={busy} placeholder="Write your answer" className="text-input mt-4 resize-y" />
      )}
      {result && (
        <section aria-label="Answer explanation" className="mt-4 rounded-xl border border-brand-100 bg-brand-50 p-4 text-sm leading-6 text-ink">
          <h4 className="mb-1 font-semibold text-brand-800">Why this is the answer</h4>
          <p className="whitespace-pre-wrap break-words">{result.explanation}{' '}<span className="citation">p. {result.citation.page_number}</span></p>
          {result.evaluation_guidance && result.evaluation_guidance !== result.explanation && <p className="mt-2 break-words">{result.evaluation_guidance}</p>}
          <details className="mt-2">
            <summary className="cursor-pointer font-semibold text-brand-800">View source passage</summary>
            <p className="mt-1 break-words text-xs font-semibold">{result.citation.filename} · Page {result.citation.page_number}</p>
            <p className="mt-1 whitespace-pre-wrap break-words">{result.citation.excerpt}</p>
            <button type="button" className="mt-1 rounded text-xs font-semibold text-brand-800 underline" onClick={() => onOpenPage({ ...result.citation, document_id: documentId })}>Open page {result.citation.page_number}</button>
          </details>
        </section>
      )}
    </div>
  )
}

export default function DocumentQuiz({ document, projectName, onClose, onAttemptChange, onOpenPage }) {
  const [type, setType] = useState('mixed')
  const [count, setCount] = useState(5)
  const [quiz, setQuiz] = useState(null)
  const [answers, setAnswers] = useState({})
  const [index, setIndex] = useState(0)
  const [confirmEnd, setConfirmEnd] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const request = useRef(null)
  const retry = useRef(null)
  const confirmPanel = useRef(null)
  const reviewed = quiz?.status === 'submitted'
  const hasAttempt = quiz?.status === 'active' || reviewed
  const questions = reviewed ? quiz.results.map((result) => result.question) : quiz?.questions || []
  const current = questions[index]
  const answered = questions.filter((question) => answers[question.id]?.trim()).length

  useEffect(() => () => request.current?.abort(), [])
  useEffect(() => {
    onAttemptChange(hasAttempt)
    return () => onAttemptChange(false)
  }, [hasAttempt, onAttemptChange])
  useEffect(() => { if (confirmEnd) confirmPanel.current?.focus() }, [confirmEnd])

  async function run(label, action, fallback) {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setBusy(label)
    setError('')
    try {
      await action(controller.signal)
    } catch (failure) {
      if (controller.signal.aborted) return
      if (quiz?.quiz_id && failure.response?.status === 404) {
        setQuiz(null)
        setAnswers({})
        setError('This quiz expired or is no longer available. Generate a new quiz to continue.')
      } else {
        setError(getErrorMessage(failure, fallback))
      }
    } finally {
      if (request.current === controller) {
        request.current = null
        if (!controller.signal.aborted) setBusy('')
      }
    }
  }

  function reset() {
    setQuiz(null)
    setAnswers({})
    setIndex(0)
    setError('')
    setConfirmEnd(false)
  }

  function generate(event) {
    event.preventDefault()
    reset()
    return run('Generating quiz', async (signal) => {
      const key = [document.id, type, count].join('/')
      if (retry.current?.key !== key) retry.current = { key, id: crypto.randomUUID() }
      const result = await quizService.generate(
        document.id, { type, question_count: count }, signal, setBusy, retry.current.id,
      )
      retry.current = null
      if (!signal.aborted) setQuiz(result)
    }, 'Could not generate a quiz.')
  }

  function submit() {
    setConfirmEnd(false)
    const payload = quiz.questions.filter((question) => answers[question.id]?.trim()).map((question) => (
      question.type === 'mcq'
        ? { question_id: question.id, option_id: answers[question.id] }
        : { question_id: question.id, text: answers[question.id].trim() }
    ))
    return run('Submitting quiz', async (signal) => {
      let result
      try {
        result = await quizService.submit(quiz.quiz_id, payload, signal)
      } catch (failure) {
        if (failure.response || signal.aborted) throw failure
        result = await quizService.get(quiz.quiz_id, signal)
        if (result.status !== 'submitted') throw failure
      }
      if (!signal.aborted) {
        setQuiz(result)
        setIndex(0)
      }
    }, 'Could not submit your answers.')
  }

  if (!hasAttempt) {
    return (
      <section className="mt-4 border-t border-line pt-4" aria-labelledby="quiz-heading">
        <h3 id="quiz-heading" className="font-semibold text-ink">Generate a quiz</h3>
        <p className="mt-1 break-words text-sm text-muted">{document.original_filename}</p>
        <form onSubmit={generate} className="my-4 flex flex-wrap items-end gap-3">
          <div><label htmlFor="quiz-type" className="field-label">Question type</label>
            <select id="quiz-type" disabled={Boolean(busy)} value={type} onChange={(event) => setType(event.target.value)} className="text-input">
              <option value="mixed">Mixed</option>
              <option value="mcq">Multiple choice</option>
              <option value="short_answer">Short answer</option>
            </select>
          </div>
          <div><label htmlFor="quiz-count" className="field-label">Questions</label>
            <select id="quiz-count" disabled={Boolean(busy)} value={count} onChange={(event) => setCount(Number(event.target.value))} className="text-input">
              {[3, 4, 5, 6, 7, 8].map((size) => <option key={size}>{size}</option>)}
            </select>
          </div>
          <button className="primary-button min-h-[46px]" type="submit" disabled={Boolean(busy)}><CircleHelp size={16} /> Generate quiz</button>
          {busy && <button className="secondary-button" type="button" onClick={() => {
            request.current?.abort()
            setBusy('')
          }}>Cancel</button>}
        </form>
        {busy && <LoadingSpinner label={busy} />}
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {quiz?.status === 'insufficient_content' && <p role="status" className="text-sm text-muted">{quiz.detail}</p>}
      </section>
    )
  }

  return (
    <section aria-labelledby="quiz-heading">
      <header className="surface mb-5 flex flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <div className="min-w-0">
          <button type="button" onClick={reviewed ? onClose : () => setConfirmEnd('leave')} disabled={Boolean(busy)} className="mb-2 inline-flex items-center gap-1.5 rounded text-xs font-semibold text-brand-800 hover:underline"><ArrowLeft size={15} /> Back to workspace</button>
          <h2 id="quiz-heading" className="break-words text-lg font-semibold text-ink">{reviewed ? 'Quiz result' : 'Document quiz'}</h2>
          <p className="mt-0.5 break-words text-sm text-muted">{projectName} · {quiz.filename}</p>
        </div>
        {reviewed ? <button type="button" className="secondary-button" onClick={reset}>Start another quiz</button> :
          <button type="button" className="secondary-button" disabled={Boolean(busy)} onClick={() => setConfirmEnd('submit')}>End Quiz</button>}
      </header>
      {confirmEnd && (
        <div ref={confirmPanel} tabIndex={-1} className="surface mb-4 flex scroll-mt-20 flex-wrap items-center justify-between gap-3 p-4" role="group" aria-labelledby="quiz-confirmation">
          <p id="quiz-confirmation" className="text-sm text-ink">{confirmEnd === 'leave' ? 'Leave this quiz and discard your answers?' : questions.length === answered ? 'Submit your answers and see your result?' : `Submit with ${questions.length - answered} unanswered?`}</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="secondary-button" onClick={() => setConfirmEnd(false)}>Keep working</button>
            <button type="button" className="primary-button" onClick={confirmEnd === 'leave' ? onClose : submit}>{confirmEnd === 'leave' ? 'Leave quiz' : 'Submit quiz'}</button>
          </div>
        </div>
      )}
      {busy && <LoadingSpinner label={busy} />}
      {error && <div className="mb-4"><ErrorMessage>{error}</ErrorMessage></div>}
      <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_13rem]">
        <div className="min-w-0">
          <div className="mb-3 flex flex-wrap justify-between gap-2 text-xs font-medium text-muted" aria-live="polite">
            <span>Question {index + 1} of {questions.length}</span>
            <span>{reviewed ? (quiz.mcq_total ? `Multiple choice score ${quiz.mcq_correct}/${quiz.mcq_total}` : 'Short-answer review') : `${answered} answered`}</span>
          </div>
          <progress className="quiz-progress mb-4 block h-1.5 w-full" max={questions.length} value={index + 1} aria-label="Question progress" />
          <div className="surface p-4 sm:p-6">
            {current && <QuestionCard key={current.id} question={current} result={reviewed ? quiz.results[index] : null} answer={answers[current.id]} busy={Boolean(busy)} documentId={document.id} onOpenPage={onOpenPage} onAnswer={(value) => setAnswers((previous) => ({ ...previous, [current.id]: value }))} />}
            <div className="mt-5 flex flex-wrap justify-between gap-2">
              <button type="button" className="secondary-button" disabled={index === 0 || Boolean(busy)} onClick={() => setIndex(index - 1)}><ArrowLeft size={16} /> Previous</button>
              {index < questions.length - 1 ? <button type="button" className="primary-button" disabled={Boolean(busy)} onClick={() => setIndex(index + 1)}>Next question <ArrowRight size={16} /></button> :
                !reviewed && <button type="button" className="primary-button" disabled={Boolean(busy)} onClick={() => setConfirmEnd('submit')}>Finish quiz <ArrowRight size={16} /></button>}
            </div>
          </div>
        </div>
        <aside className="space-y-4">
          <nav className="surface p-4" aria-label="Quiz questions">
            <h3 className="text-sm font-semibold text-ink">Questions</h3>
            <ol className="mt-3 grid grid-cols-4 gap-2">
              {questions.map((question, number) => {
                const status = questionStatus(reviewed ? quiz.results[number] : null, answers[question.id])
                return <li key={question.id}><button type="button" aria-label={`Question ${number + 1}, ${status}`} aria-current={number === index ? 'step' : undefined} onClick={() => setIndex(number)} disabled={Boolean(busy)} className={`min-h-9 w-full rounded-lg border text-xs font-semibold ${STATUS_STYLES[status]} ${number === index ? 'ring-2 ring-brand-500 ring-offset-1 ring-offset-surface' : ''}`}>{number + 1}</button></li>
              })}
            </ol>
            <ul className="mt-3 space-y-1 text-xs text-muted">
              {(reviewed ? ['correct', 'incorrect', 'answered', 'unanswered'] : ['answered', 'unanswered']).map((status) => <li key={status} className="flex items-center gap-2 capitalize"><span className={`size-3 rounded border ${STATUS_STYLES[status]}`} aria-hidden="true" />{status}</li>)}
            </ul>
          </nav>
          <div className="surface p-4"><p className="text-xs text-muted">Source document</p><p className="mt-1 break-words text-sm font-semibold text-ink">{quiz.filename}</p></div>
        </aside>
      </div>
    </section>
  )
}
