import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, BookOpen, FileText, Plus } from 'lucide-react'
import { Link, useParams } from 'react-router-dom'
import { getErrorMessage } from '../api/axios.js'
import EmptyState from '../components/common/EmptyState.jsx'
import ConfirmationDialog from '../components/common/ConfirmationDialog.jsx'
import { ErrorMessage, Toast } from '../components/common/Feedback.jsx'
import DocumentList from '../components/documents/DocumentList.jsx'
import DocumentUpload from '../components/documents/DocumentUpload.jsx'
import ProjectSearch from '../components/documents/ProjectSearch.jsx'
import LoadingSpinner from '../components/common/LoadingSpinner.jsx'
import AppLayout from '../components/layout/AppLayout.jsx'
import { documentService } from '../services/documentService.js'
import { projectService } from '../services/projectService.js'

export default function ProjectDetails() {
  const { projectId } = useParams()
  const [project, setProject] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [documents, setDocuments] = useState([])
  const [documentsLoading, setDocumentsLoading] = useState(true)
  const [documentsError, setDocumentsError] = useState('')
  const [uploadOpen, setUploadOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deletingId, setDeletingId] = useState(null)
  const [searchRevision, setSearchRevision] = useState(0)
  const [toast, setToast] = useState('')

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    projectService.get(projectId)
      .then((data) => { if (active) setProject(data) })
      .catch((requestError) => {
        if (!active) return
        setError(requestError.response?.status === 404 || requestError.response?.status === 422 ? 'This project could not be found.' : getErrorMessage(requestError, 'Could not load this project.'))
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [projectId])

  const loadDocuments = useCallback(async () => {
    setDocumentsLoading(true)
    setDocumentsError('')
    try {
      setDocuments(await documentService.getProjectDocuments(projectId))
    } catch (requestError) {
      setDocumentsError(getErrorMessage(requestError, 'Could not load this project’s documents.'))
    } finally {
      setDocumentsLoading(false)
    }
  }, [projectId])

  useEffect(() => { loadDocuments() }, [loadDocuments])

  function showToast(message) {
    setToast(message)
    window.setTimeout(() => setToast(''), 3500)
  }

  async function handleUploaded(document) {
    setUploadOpen(false)
    setDocuments((current) => [document, ...current.filter((item) => item.id !== document.id)])
    showToast('Document uploaded.')
    await loadDocuments()
  }

  async function handleDelete() {
    if (!deleteTarget || deletingId) return
    const target = deleteTarget
    setDeletingId(target.id)
    setDocumentsError('')
    try {
      await documentService.deleteDocument(target.id)
      setDocuments((current) => current.filter((item) => item.id !== target.id))
      setSearchRevision((current) => current + 1)
      setDeleteTarget(null)
      showToast('Document deleted.')
    } catch (requestError) {
      setDocumentsError(getErrorMessage(requestError, 'Could not delete this document.'))
      setDeleteTarget(null)
    } finally {
      setDeletingId(null)
    }
  }

  return (
    <AppLayout>
      <Link to="/dashboard" className="inline-flex items-center gap-2 text-sm font-medium text-slate-500 transition hover:text-brand-700"><ArrowLeft size={16} /> Back to projects</Link>
      {loading ? <LoadingSpinner label="Opening project" /> : error ? <div className="mt-8"><ErrorMessage>{error}</ErrorMessage><Link to="/dashboard" className="mt-4 inline-block text-sm font-semibold text-brand-700 hover:underline">Return to dashboard</Link></div> : (
        <>
          <div className="mt-8 border-b border-line pb-7"><div className="flex h-11 w-11 items-center justify-center rounded-xl bg-brand-50 text-brand-600"><BookOpen size={20} /></div><h1 className="mt-5 break-words text-3xl font-semibold tracking-tight text-ink">{project.name}</h1><p className="mt-2 max-w-2xl whitespace-pre-wrap text-sm leading-6 text-muted">{project.description || 'No description added yet.'}</p><p className="mt-4 text-xs text-slate-400">Created {new Date(project.created_at).toLocaleDateString(undefined, { month: 'long', day: 'numeric', year: 'numeric' })}</p></div>
          <section className="pt-7" aria-labelledby="documents-heading">
            <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-2">
                <FileText size={18} className="text-slate-500" />
                <h2 id="documents-heading" className="text-lg font-semibold text-ink">Documents</h2>
                <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">{documents.length}</span>
              </div>
              {!uploadOpen && <button type="button" className="primary-button self-start sm:self-auto" onClick={() => setUploadOpen(true)}><Plus size={16} /> Upload document</button>}
            </div>

            {uploadOpen && <div className="mb-5"><DocumentUpload projectId={projectId} onUploaded={handleUploaded} onCancel={() => setUploadOpen(false)} /></div>}
            {documentsError && <div className="mb-4"><ErrorMessage onDismiss={() => setDocumentsError('')}>{documentsError}</ErrorMessage><button type="button" onClick={loadDocuments} className="mt-2 text-sm font-medium text-brand-700 hover:underline">Try again</button></div>}
            {documentsLoading ? <LoadingSpinner label="Loading documents" /> : documents.length === 0 && !documentsError ? (
              <EmptyState
                title="No documents yet"
                description="Upload a PDF, DOCX, PPTX, or TXT file to keep it with this project."
              />
            ) : <DocumentList documents={documents} onDelete={setDeleteTarget} deletingId={deletingId} />}
          </section>
          <ProjectSearch key={`${projectId}-${searchRevision}`} projectId={projectId} />
          <ConfirmationDialog
            open={Boolean(deleteTarget)}
            title="Delete this document?"
            description={`“${deleteTarget?.original_filename || ''}” will be permanently removed from this project.`}
            confirmLabel="Delete document"
            loading={Boolean(deletingId)}
            onCancel={() => setDeleteTarget(null)}
            onConfirm={handleDelete}
          />
          <Toast message={toast} onClose={() => setToast('')} />
        </>
      )}
    </AppLayout>
  )
}
