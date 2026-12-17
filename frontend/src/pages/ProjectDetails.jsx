import { useCallback, useEffect, useState } from 'react'
import { ChevronRight, FileSearch, Files, Search } from 'lucide-react'
import { Link, useSearchParams } from 'react-router-dom'
import { getErrorMessage } from '../api/axios.js'
import ConfirmationDialog from '../components/common/ConfirmationDialog.jsx'
import { ErrorMessage, Toast } from '../components/common/Feedback.jsx'
import DocumentList, { isStudySource } from '../components/documents/DocumentList.jsx'
import DocumentSummary from '../components/documents/DocumentSummary.jsx'
import DocumentQuiz from '../components/documents/DocumentQuiz.jsx'
import ExamAnswer from '../components/documents/ExamAnswer.jsx'
import DocumentUpload from '../components/documents/DocumentUpload.jsx'
import ProjectSearch from '../components/documents/ProjectSearch.jsx'
import SourcePage from '../components/documents/SourcePage.jsx'
import usePageCounts from '../components/documents/usePageCounts.js'
import ProjectChat from '../components/projects/ProjectChat.jsx'
import RetrievedPassages from '../components/projects/RetrievedPassages.jsx'
import LoadingSpinner from '../components/common/LoadingSpinner.jsx'
import { useWorkspace } from '../context/WorkspaceContext.jsx'
import { documentService } from '../services/documentService.js'
import { projectService } from '../services/projectService.js'

const TOOLS = [
  ['chat', 'Q&A'], ['summary', 'Summary'], ['exam', 'Exam Answer'], ['quiz', 'Quiz'],
]

export default function ProjectDetails({ projectId }) {
  const [params, setParams] = useSearchParams()
  const { refreshProject } = useWorkspace()
  const [project, setProject] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [documents, setDocuments] = useState([])
  const [documentsLoading, setDocumentsLoading] = useState(true)
  const [documentsError, setDocumentsError] = useState('')
  const [excludedIds, setExcludedIds] = useState([])
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deletingId, setDeletingId] = useState(null)
  const [searchRevision, setSearchRevision] = useState(0)
  const [toast, setToast] = useState('')
  const [source, setSource] = useState(null)
  const [quizAttempt, setQuizAttempt] = useState(false)
  const [passageMessage, setPassageMessage] = useState(null)

  const pageCounts = usePageCounts(documents)
  const displayedDocuments = documents.map((document) => ({ ...document, pageCount: pageCounts[document.id] }))
  const selectedDocuments = displayedDocuments.filter((document) => isStudySource(document) && !excludedIds.includes(document.id))
  const toolParam = params.get('tool')
  const examMarks = ['2', '5', '10'].includes(toolParam) ? Number(toolParam) : null
  const requestedTool = examMarks ? 'exam' : toolParam
  const activeTool = requestedTool === 'search' || TOOLS.some(([id]) => id === requestedTool) ? requestedTool : 'chat'
  const requestedDocumentId = params.get('document')
  const toolDocument = selectedDocuments.find((item) => item.id === requestedDocumentId) || selectedDocuments[0]
  const toolNeedsDocument = activeTool !== 'chat' && activeTool !== 'search'
  const quizFocused = activeTool === 'quiz' && quizAttempt && Boolean(toolDocument)

  useEffect(() => {
    let active = true
    projectService.get(projectId)
      .then((data) => { if (active) setProject(data) })
      .catch((failure) => {
        if (!active) return
        setError([404, 422].includes(failure.response?.status) ? 'This project could not be found.' : getErrorMessage(failure, 'Could not load this project.'))
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [projectId])

  const loadDocuments = useCallback(async (signal) => {
    setDocumentsLoading(true)
    setDocumentsError('')
    try {
      const items = await documentService.getProjectDocuments(projectId, signal)
      if (!signal?.aborted) setDocuments(items)
    } catch (failure) {
      if (!signal?.aborted) setDocumentsError(getErrorMessage(failure, 'Could not load this project’s documents.'))
    } finally {
      if (!signal?.aborted) setDocumentsLoading(false)
    }
  }, [projectId])

  useEffect(() => {
    const controller = new AbortController()
    loadDocuments(controller.signal)
    return () => controller.abort()
  }, [loadDocuments])

  function changeTool(tool) {
    if (tool === activeTool) return
    setParams((current) => {
      const next = new URLSearchParams(current)
      if (tool === 'chat') next.delete('tool')
      else next.set('tool', tool)
      return next
    })
  }

  function selectDocument(id) {
    setParams((current) => {
      const next = new URLSearchParams(current)
      next.set('document', id)
      return next
    }, { replace: true })
  }

  function handleUploaded(document) {
    setDocuments((current) => [document, ...current.filter((item) => item.id !== document.id)])
    refreshProject(projectId)
    setToast('Document uploaded.')
  }

  async function handleDelete() {
    if (!deleteTarget || deletingId) return
    setDeletingId(deleteTarget.id)
    setDocumentsError('')
    try {
      await documentService.deleteDocument(deleteTarget.id)
      setDocuments((current) => current.filter((item) => item.id !== deleteTarget.id))
      setSearchRevision((current) => current + 1)
      refreshProject(projectId)
      setToast('Document deleted.')
    } catch (failure) {
      setDocumentsError(getErrorMessage(failure, 'Could not delete this document.'))
    } finally {
      setDeleteTarget(null)
      setDeletingId(null)
    }
  }

  if (loading) return <div className="page-shell"><LoadingSpinner label="Opening project" /></div>
  if (error) return <div className="page-shell"><ErrorMessage>{error}</ErrorMessage><Link to="/dashboard" className="mt-4 inline-block text-sm font-semibold text-brand-700 hover:underline">Return to projects</Link></div>

  return (
    <div className="page-shell !max-w-none">
      <header className={quizFocused ? 'hidden' : 'mb-5 flex flex-wrap items-end justify-between gap-3'}>
        <div className="min-w-0">
          <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-xs text-muted"><Link to="/dashboard" className="font-medium hover:text-brand-700">Projects</Link><ChevronRight size={13} /><span>Workspace</span></nav>
          <h1 className="page-title mt-2 break-words">{project.name}</h1>
          {project.description && <p className="mt-1 max-w-2xl whitespace-pre-wrap break-words text-sm text-muted">{project.description}</p>}
        </div>
        <button type="button" className="secondary-button" onClick={() => changeTool('search')} aria-pressed={activeTool === 'search'}><Search size={16} /> Search documents</button>
      </header>
      <nav aria-label="Workspace panels" className={quizFocused ? 'hidden' : 'mb-4 flex flex-wrap gap-2 text-sm min-[1150px]:hidden'}>
        <a className="secondary-button" href="#workspace-panel">Workspace</a>
        <a className="secondary-button" href="#sources"><Files size={15} /> Sources</a>
        <a className="secondary-button" href="#passages"><FileSearch size={15} /> Passages</a>
      </nav>

      <div className={quizFocused ? 'mx-auto max-w-5xl' : 'grid items-start gap-4 md:grid-cols-[minmax(12rem,0.85fr)_minmax(0,2fr)] min-[1150px]:items-stretch min-[1150px]:grid-cols-[minmax(195px,0.95fr)_minmax(0,2.5fr)_minmax(210px,1fr)]'}>
        <aside id="sources" className={quizFocused ? 'hidden' : 'surface order-2 scroll-mt-20 p-4 md:col-start-1 md:row-span-2 md:row-start-1 min-[1150px]:row-span-1 min-[1150px]:min-h-[34rem]'} aria-labelledby="sources-heading">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-1">
            <h2 id="sources-heading" className="font-semibold text-ink">Sources</h2>
            <span className="text-xs text-muted">{selectedDocuments.length} of {documents.length} selected</span>
          </div>
          <DocumentUpload projectId={projectId} onUploaded={handleUploaded} />
          {documentsError && <div className="mt-3"><ErrorMessage>{documentsError}</ErrorMessage><button type="button" onClick={() => { loadDocuments(); refreshProject(projectId) }} className="mt-2 text-sm font-semibold text-brand-700 hover:underline">Try again</button></div>}
          {documentsLoading && <LoadingSpinner label="Loading documents" />}
          {documents.length ? <DocumentList documents={displayedDocuments} selected={selectedDocuments.map(({ id }) => id)} focusedId={requestedDocumentId} onOpenPage={setSource}
            onSelect={(id) => setExcludedIds((items) => items.includes(id) ? items.filter((item) => item !== id) : [...items, id])} onDelete={setDeleteTarget} deletingId={deletingId} /> :
            !documentsLoading && !documentsError && <p className="mt-3 text-sm text-muted">No documents in this project yet.</p>}
        </aside>

        <section id="workspace-panel" className={quizFocused ? 'min-w-0' : 'surface order-1 scroll-mt-20 md:col-start-2 md:row-start-1'} aria-label="Study workspace">
          <nav className={quizFocused ? 'hidden' : 'flex flex-wrap items-center gap-1 rounded-t-2xl border-b border-line bg-canvas/60 p-2.5 sm:px-3'} aria-label="Study tools">
            {TOOLS.map(([tool, label]) => (
              <button type="button" key={tool} aria-pressed={activeTool === tool} onClick={() => changeTool(tool)} className={`rounded-lg px-2.5 py-2 text-sm font-medium ${activeTool === tool ? 'bg-surface text-brand-800 shadow-sm ring-1 ring-line' : 'text-muted hover:bg-surface hover:text-ink'}`}>{label}</button>
            ))}
          </nav>
          <div hidden={activeTool !== 'chat'}>
            <ProjectChat selectedDocuments={selectedDocuments} multiple={documents.length > 1} projectId={projectId} onPassages={setPassageMessage} onOpenPage={setSource} />
          </div>
          {activeTool === 'search' && <div className="p-4"><ProjectSearch key={searchRevision} projectId={projectId} /></div>}
          {toolNeedsDocument && (
            <div className={quizFocused ? undefined : 'p-4'}>
              {selectedDocuments.length > 0 ? (
                <>
                  <div hidden={quizFocused}>
                    <label htmlFor="study-source" className="field-label">Study document</label>
                    <select id="study-source" className="text-input" value={toolDocument.id} onChange={(event) => selectDocument(event.target.value)}>
                      {selectedDocuments.map((document) => <option value={document.id} key={document.id}>{document.original_filename}</option>)}
                    </select>
                  </div>
                  {activeTool === 'summary' && <DocumentSummary key={toolDocument.id} document={toolDocument} />}
                  {activeTool === 'quiz' && <DocumentQuiz key={toolDocument.id} document={toolDocument} projectName={project.name} onClose={() => changeTool('chat')} onAttemptChange={setQuizAttempt} onOpenPage={setSource} />}
                  {activeTool === 'exam' && <ExamAnswer key={toolDocument.id} document={toolDocument} marks={examMarks ?? 2} onMarksChange={(marks) => changeTool(String(marks))} />}
                </>
              ) : documentsLoading ? <LoadingSpinner label="Loading study documents" /> :
                <p className="rounded-xl bg-canvas p-4 text-sm text-muted">Select a processed document in Sources to use this tool.</p>}
            </div>
          )}
        </section>

        <div className={quizFocused ? 'hidden' : 'order-3 min-w-0 md:col-start-2 min-[1150px]:col-start-3 min-[1150px]:row-start-1'}><RetrievedPassages message={passageMessage} onOpenPage={setSource} /></div>
      </div>
      {source && <SourcePage key={`${source.document_id}-${source.page_number}`} source={source} onClose={() => setSource(null)} />}
      <ConfirmationDialog open={Boolean(deleteTarget)} title="Delete this document?" description={`“${deleteTarget?.original_filename || ''}” will be permanently removed from this project.`} confirmLabel="Delete document" loading={Boolean(deletingId)} onCancel={() => setDeleteTarget(null)} onConfirm={handleDelete} />
      <Toast message={toast} onClose={() => setToast('')} />
    </div>
  )
}
