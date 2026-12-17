import { label } from '../sourceLabel.js'
import { useEffect, useRef, useState } from 'react'
import { ArrowUp, BookOpen, Copy, FileSearch, MessageCircle, Plus, Trash2 } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { getErrorMessage } from '../../api/axios.js'
import { projectService } from '../../services/projectService.js'
import { useWorkspace } from '../../context/WorkspaceContext.jsx'
import ConfirmationDialog from '../common/ConfirmationDialog.jsx'
import { ErrorMessage } from '../common/Feedback.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'
import ChatAnswerMarkdown from './ChatAnswerMarkdown.jsx'

function AnswerMessage({ multiple, message, onPassages, onOpenPage }) {
  const [copyStatus, setCopyStatus] = useState('')
  const sources = new Map(message.sources.map((source) => [source.source_id, source]))

  async function copy() {
    try {
      await navigator.clipboard.writeText(message.content.replace(/\[(S\d+)\]/g, (token, id) => {
        const source = sources.get(id)
        return source ? `[${source.filename}, ${label(source, true)}]` : token
      }))
      setCopyStatus('Copied')
    } catch {
      setCopyStatus('Could not copy')
    }
  }

  return (
    <article data-chat-answer className="flex gap-2.5">
      <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-brand-100 text-brand-700"><BookOpen size={16} aria-hidden="true" /></span>
      <div className="min-w-0 flex-1">
        <p className="mb-1 text-sm font-semibold text-ink">AskCampus</p>
        <ChatAnswerMarkdown multiple={multiple} content={message.content} sources={sources} openSource={(source) => {
          onPassages({ ...message, selected: source.source_id })
          onOpenPage(source)
        }} />
        <div className="mt-2 flex flex-wrap items-center gap-3 text-xs font-medium text-muted">
          <button type="button" className="inline-flex items-center gap-1.5 rounded py-1 hover:text-brand-800" onClick={copy}><Copy size={14} /> Copy</button>
          {sources.size > 0 && <a href="#passages" className="inline-flex items-center gap-1.5 rounded py-1 hover:text-brand-800" onClick={() => onPassages(message)}><FileSearch size={14} /> View passages</a>}
          <span role="status">{copyStatus}</span>
        </div>
      </div>
    </article>
  )
}

function ConversationChat({ selectedDocuments, multiple, projectId, conversationId, onSaved, onSending, onPassages, onOpenPage }) {
  const [question, setQuestion] = useState('')
  const [messages, setMessages] = useState([])
  const [historyLoading, setHistoryLoading] = useState(Boolean(conversationId))
  const [historyError, setHistoryError] = useState('')
  const [historyRevision, setHistoryRevision] = useState(0)
  const [sendError, setSendError] = useState('')
  const [stage, setStage] = useState("")
  const [pendingQuestion, setPendingQuestion] = useState('')
  const activeRequest = useRef(null)
  const retry = useRef(null)
  const scrollArea = useRef(null)
  const savedCallback = useRef(onSaved)
  savedCallback.current = onSaved

  useEffect(() => {
    onPassages(messages.findLast((message) => message.role === 'assistant') || null)
    return () => onPassages(null)
  }, [messages, onPassages])

  useEffect(() => {
    const area = scrollArea.current
    if (!area) return
    const answer = area.querySelector('li:last-child [data-chat-answer]')
    if (!pendingQuestion && answer && answer.offsetHeight > area.clientHeight) {
      area.scrollTop += answer.getBoundingClientRect().top - area.getBoundingClientRect().top
    } else {
      area.scrollTop = area.scrollHeight
    }
  }, [messages, pendingQuestion])

  useEffect(() => () => {
    if (activeRequest.current) {
      activeRequest.current.abort()
      onSending(false)
    }
  }, [onSending])

  useEffect(() => {
    if (!conversationId) return

    const controller = new AbortController()
    setHistoryLoading(true)
    setHistoryError('')
    projectService.getConversationMessages(conversationId, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setMessages(data) })
      .catch((error) => {
        if (!controller.signal.aborted) setHistoryError(getErrorMessage(error, 'Could not load messages.'))
      })
      .finally(() => { if (!controller.signal.aborted) setHistoryLoading(false) })
    return () => controller.abort()
  }, [conversationId, historyRevision])

  async function handleSubmit(event) {
    event.preventDefault()
    const submittedQuestion = question.trim()
    if (activeRequest.current || historyLoading || historyError || !selectedDocuments.length || !submittedQuestion) return

    const documentIds = selectedDocuments.map((item) => item.id)
    const scope = documentIds.join(',')
    const requestId = retry.current?.question === submittedQuestion && retry.current.scope === scope ? retry.current.id : crypto.randomUUID()
    retry.current = { question: submittedQuestion, scope, id: requestId }
    const controller = new AbortController()
    activeRequest.current = controller
    setQuestion('')
    setSendError('')
    setStage("Finding relevant passages")
    setPendingQuestion(submittedQuestion)
    onSending(true)

    try {
      const response = await projectService.askQuestion(projectId, {
        question: submittedQuestion,
        conversation_id: conversationId,
        request_id: requestId,
        document_ids: documentIds,
      }, controller.signal, setStage)
      if (controller.signal.aborted) return
      retry.current = null
      if (conversationId === response.conversation_id) {
        setHistoryLoading(true)
        setHistoryRevision((current) => current + 1)
      }
      savedCallback.current(response.conversation_id)
    } catch (error) {
      if (!controller.signal.aborted) {
        setQuestion(submittedQuestion)
        setSendError(getErrorMessage(error, 'Could not answer this question.'))
      }
    } finally {
      if (activeRequest.current === controller) activeRequest.current = null
      if (!controller.signal.aborted) {
        setPendingQuestion('')
        onSending(false)
      }
    }
  }

  return (
    <div className="min-w-0">
      <div ref={scrollArea} className="min-h-56 space-y-4 px-4 py-5 sm:px-5 md:min-h-[22rem] min-[1150px]:max-h-[min(62vh,44rem)] min-[1150px]:overflow-y-auto">
      {!historyLoading && !historyError && !messages.length && !pendingQuestion && (
        <div className="grid min-h-[12rem] place-content-center rounded-xl border border-dashed border-line bg-brand-50/40 px-5 text-center md:min-h-[18rem]">
          <span className="mx-auto grid size-11 place-items-center rounded-xl bg-brand-100 text-brand-700"><MessageCircle size={20} aria-hidden="true" /></span>
          <h3 className="mt-3 font-semibold text-ink">Ask your documents</h3>
          <p className="mx-auto mt-1 max-w-xs text-sm leading-6 text-muted">Ask about a topic in this project. Answers include page citations when sources support them.</p>
        </div>
      )}
      {(messages.length > 0 || pendingQuestion) && (
        <ol className="space-y-5" aria-label="Chat messages" aria-live="polite">
          {messages.map((message) => (
            <li key={message.id}>
              {message.role === 'user' ? <UserMessage content={message.content} /> : (
                <AnswerMessage multiple={multiple} message={message} onPassages={onPassages} onOpenPage={onOpenPage} />
              )}
            </li>
          ))}
          {pendingQuestion && <li><UserMessage content={pendingQuestion} /></li>}
        </ol>
      )}
      {historyLoading && <LoadingSpinner label="Loading messages" />}
      {historyError && (
        <div className="mt-3">
          <ErrorMessage>{historyError}</ErrorMessage>
          <button type="button" className="mt-2 text-sm font-medium text-brand-700 hover:underline" onClick={() => setHistoryRevision((current) => current + 1)}>
            Reload messages
          </button>
        </div>
      )}
      {pendingQuestion && <div className="flex items-center justify-center gap-3">
        <LoadingSpinner label={stage} />
        <button type="button" className="secondary-button" onClick={() => {
          activeRequest.current?.abort()
          setQuestion(pendingQuestion)
          setPendingQuestion('')
          onSending(false)
        }}>Cancel</button>
      </div>}
      {sendError && <div className="mt-3"><ErrorMessage>{sendError}</ErrorMessage></div>}
      </div>
      <form className="border-t border-line bg-canvas/60 p-3 sm:p-4" onSubmit={handleSubmit}>
        <div className="flex items-center gap-2 rounded-xl border border-line bg-surface p-1.5 focus-within:border-brand-500">
        <label className="sr-only" htmlFor="chat-question">Question about your documents</label>
        <input
          id="chat-question"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          maxLength={512}
          disabled={Boolean(pendingQuestion)}
          required
          placeholder={messages.length ? "Ask a follow-up question…" : "Ask about your documents…"}
          className="min-w-0 flex-1 rounded-lg bg-transparent px-2.5 py-2 text-sm text-ink outline-none placeholder:text-muted"
        />
        <button type="submit" className="primary-button p-2.5" aria-label="Send question" disabled={!selectedDocuments.length || historyLoading || Boolean(historyError || pendingQuestion) || !question.trim()}>
          <ArrowUp size={18} aria-hidden="true" />
        </button>
        </div>
        <p className="mt-2 break-words text-xs text-muted">{selectedDocuments.length
          ? 'Searching ' + selectedDocuments.map((item) => item.original_filename).join(', ')
          : 'Select a document in Sources to ask a question.'}</p>
      </form>
    </div>
  )
}

function UserMessage({ content }) {
  return (
    <div className="ml-auto w-fit max-w-[90%] rounded-xl rounded-br-sm bg-accent px-4 py-3 text-white">
      <span className="sr-only">You asked</span>
      <p className="whitespace-pre-wrap break-words text-sm leading-6">{content}</p>
    </div>
  )
}

export default function ProjectChat({ selectedDocuments, multiple, projectId, onPassages, onOpenPage }) {
  const { refreshProject } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const [conversations, setConversations] = useState(null)
  const [listError, setListError] = useState('')
  const [listRevision, setListRevision] = useState(0)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [sending, setSending] = useState(false)
  const [draftRevision, setDraftRevision] = useState(0)
  const deleteRequest = useRef(null)
  const selection = params.get('conversation')
  const conversationId = selection === 'new' ? null : selection || conversations?.[0]?.id || null
  const listLoading = conversations === null && !listError
  const activeChat = conversations?.find((item) => item.id === conversationId)

  useEffect(() => {
    const controller = new AbortController()
    setListError('')
    projectService.listConversations(projectId, controller.signal)
      .then((data) => { if (!controller.signal.aborted) setConversations(data) })
      .catch((error) => {
        if (!controller.signal.aborted) setListError(getErrorMessage(error, 'Could not load conversations.'))
      })
    return () => controller.abort()
  }, [projectId, listRevision])

  useEffect(() => () => deleteRequest.current?.abort(), [])

  function selectConversation(id) {
    setParams((current) => {
      const next = new URLSearchParams(current)
      next.set('conversation', id || 'new')
      return next
    }, { replace: true })
  }

  function handleSaved(id) {
    if (selection !== id) selectConversation(id)
    setListRevision((current) => current + 1)
    refreshProject(projectId)
  }

  function startNewChat() {
    setDraftRevision((current) => current + 1)
    selectConversation(null)
  }

  async function handleDelete() {
    if (!deleteTarget || deleteRequest.current) return

    const controller = new AbortController()
    deleteRequest.current = controller
    setDeleting(true)
    setDeleteError('')
    try {
      await projectService.deleteConversation(deleteTarget.id, controller.signal)
      if (controller.signal.aborted) return
      setConversations((current) => current?.filter((item) => item.id !== deleteTarget.id) ?? null)
      if (conversationId === deleteTarget.id) selectConversation(null)
      setListRevision((current) => current + 1)
      refreshProject(projectId)
      setDeleteTarget(null)
    } catch (error) {
      if (!controller.signal.aborted) {
        setDeleteError(getErrorMessage(error, 'Could not delete this conversation.'))
        setDeleteTarget(null)
      }
    } finally {
      deleteRequest.current = null
      if (!controller.signal.aborted) setDeleting(false)
    }
  }

  return (
    <section className="min-w-0" aria-labelledby="chat-heading">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
        <h2 id="chat-heading" className="min-w-0 break-words text-sm font-semibold text-ink">{activeChat?.title || 'Project chat'}</h2>
        <button type="button" className="secondary-button px-2.5 py-1.5 text-xs" disabled={sending || deleting} onClick={startNewChat}><Plus size={15} /> New chat</button>
      </header>
      <details className="border-b border-line px-4 py-2">
        <summary className="cursor-pointer rounded py-1 text-xs font-semibold text-brand-800">Project conversations</summary>
        <div className="space-y-2 pb-2">
          {listLoading && <LoadingSpinner label="Loading conversations" />}
          {listError && (
            <div>
              <ErrorMessage>{listError}</ErrorMessage>
              <button type="button" className="mt-2 text-sm font-medium text-brand-700 hover:underline" onClick={() => setListRevision((current) => current + 1)}>
                Reload conversations
              </button>
            </div>
          )}
          {deleteError && <ErrorMessage>{deleteError}</ErrorMessage>}
          {conversations?.length === 0 && <p className="px-2 text-sm text-muted">No saved conversations yet.</p>}
          {conversations?.length > 0 && (
            <ul className="max-h-72 space-y-1 overflow-y-auto">
              {conversations.map((conversation) => (
                <li key={conversation.id} className={`flex items-start rounded-lg ${conversation.id === conversationId ? 'bg-brand-50' : ''}`}>
                  <button
                    type="button"
                    aria-current={conversation.id === conversationId ? 'true' : undefined}
                    disabled={sending || deleting}
                    className="min-w-0 flex-1 break-words rounded-lg px-2.5 py-2 text-left text-sm text-ink hover:bg-canvas disabled:opacity-60"
                    onClick={() => selectConversation(conversation.id)}
                  >
                    {conversation.title}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete conversation: ${conversation.title}`}
                    disabled={sending || deleting}
                    className="m-1 shrink-0 rounded-lg p-1.5 text-muted hover:bg-danger-soft hover:text-danger-ink disabled:opacity-60"
                    onClick={() => setDeleteTarget(conversation)}
                  >
                    <Trash2 size={15} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </details>
        {(!listLoading || selection) ? (
          <ConversationChat selectedDocuments={selectedDocuments} multiple={multiple}
            key={conversationId || `new-${draftRevision}`}
            projectId={projectId}
            conversationId={conversationId}
            onSaved={handleSaved}
            onSending={setSending}
            onPassages={onPassages}
            onOpenPage={onOpenPage}
          />
        ) : <LoadingSpinner label="Loading project chat" />}
      <ConfirmationDialog
        open={Boolean(deleteTarget)}
        title="Delete this conversation?"
        description={`“${deleteTarget?.title || ''}” and all of its messages will be permanently removed.`}
        confirmLabel="Delete conversation"
        loading={deleting}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={handleDelete}
      />
    </section>
  )
}
