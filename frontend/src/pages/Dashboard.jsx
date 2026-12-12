import { useState } from 'react'
import { ArrowRight, FolderPlus, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { getErrorMessage } from '../api/axios.js'
import ConfirmationDialog from '../components/common/ConfirmationDialog.jsx'
import EmptyState from '../components/common/EmptyState.jsx'
import { ErrorMessage, Toast } from '../components/common/Feedback.jsx'
import LoadingSpinner from '../components/common/LoadingSpinner.jsx'
import DocumentStatus from '../components/documents/DocumentStatus.jsx'
import usePageCounts from '../components/documents/usePageCounts.js'
import CreateProjectModal from '../components/projects/CreateProjectModal.jsx'
import ProjectCard from '../components/projects/ProjectCard.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { chatPath, useWorkspace } from '../context/WorkspaceContext.jsx'
import { projectService } from '../services/projectService.js'

function lastActivity(project, details) {
  return [project.updated_at || project.created_at, ...(details?.chats || []).map((chat) => chat.updated_at), ...(details?.documents || []).map((file) => file.created_at)]
    .reduce((latest, date) => Date.parse(date) > Date.parse(latest) ? date : latest)
}

export default function Dashboard() {
  const { user } = useAuth()
  const { projects, details, chats, documents, loading, error, reload, addProject, removeProject } = useWorkspace()
  const recentDocuments = documents.slice(0, 5)
  const pageCounts = usePageCounts(recentDocuments)
  const [modalOpen, setModalOpen] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [actionError, setActionError] = useState('')
  const [toast, setToast] = useState('')
  const sorted = projects.map((project) => ({ project, activity: lastActivity(project, details[project.id]) }))
    .sort((a, b) => Date.parse(b.activity) - Date.parse(a.activity))
  const recent = sorted[0]?.project
  const recentChat = recent && chats.find((chat) => chat.project_id === recent.id)
  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'

  async function handleDelete() {
    if (!deleteTarget || deleting) return
    setDeleting(true)
    setActionError('')
    try {
      await projectService.remove(deleteTarget.id)
      removeProject(deleteTarget.id)
      setToast('Project deleted.')
    } catch (failure) {
      setActionError(getErrorMessage(failure, 'Could not delete the project.'))
    } finally {
      setDeleteTarget(null)
      setDeleting(false)
    }
  }

  return (
    <div className="page-shell">
      <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="page-title break-words">{greeting}, {user.username}</h1>
          <p className="mt-2 text-sm text-muted">Pick up where you left off or start a new project.</p>
        </div>
        <button className="primary-button" onClick={() => setModalOpen(true)}><Plus size={17} /> New Project</button>
      </header>

      {recent && (
        <section aria-labelledby="continue-title" className="mb-7 flex flex-wrap items-center justify-between gap-4 rounded-2xl bg-accent-strong px-5 py-5 text-white shadow-sm sm:px-6">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-accent-muted">Continue working</p>
            <h2 id="continue-title" className="mt-1 break-words text-xl font-semibold">{recent.name}</h2>
            {(recentChat || recent.description) && <p className="mt-1 line-clamp-1 break-words text-sm text-accent-muted">{recentChat ? `Recent chat · ${recentChat.title}` : recent.description}</p>}
          </div>
          <Link to={recentChat ? chatPath(recentChat) : `/projects/${recent.id}`} className="secondary-button text-brand-800">Open workspace <ArrowRight size={16} /></Link>
        </section>
      )}

      <section id="projects" aria-labelledby="projects-heading">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 id="projects-heading" className="text-lg font-semibold text-ink">Your Projects</h2>
          {!loading && !error && <span className="text-sm text-muted">{projects.length} {projects.length === 1 ? 'project' : 'projects'}</span>}
        </div>
        {error && <div className="mb-4"><ErrorMessage>{error}</ErrorMessage><button onClick={reload} className="mt-2 text-sm font-semibold text-brand-700 hover:underline">Try again</button></div>}
        {actionError && <div className="mb-4"><ErrorMessage onDismiss={() => setActionError('')}>{actionError}</ErrorMessage></div>}
        {loading ? <LoadingSpinner label="Loading projects" /> : sorted.length ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {sorted.map(({ project, activity }) => <ProjectCard key={project.id} project={project} activity={activity} documentCount={details[project.id]?.documents?.length} onDelete={setDeleteTarget} />)}
          </div>
        ) : !error && <EmptyState title="No projects yet" description="Create a project for a class, exam, or topic." action={<button className="primary-button" onClick={() => setModalOpen(true)}><FolderPlus size={17} /> Create a project</button>} />}
      </section>

      <section className="mt-7" aria-labelledby="documents-heading">
        <h2 id="documents-heading" className="mb-3 text-lg font-semibold text-ink">Recent Documents</h2>
        <div className="surface">
          {documents.length > 0 && <ul className="divide-y divide-line">
            {recentDocuments.map((document) => (
              <li key={document.id}>
                <Link to={`/projects/${document.project_id}?document=${document.id}`} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 rounded-xl px-4 py-3 hover:bg-brand-50 sm:px-5">
                  <span className="flex min-w-0 items-center gap-3">
                    <span className="grid min-h-8 min-w-9 shrink-0 place-items-center rounded-lg bg-brand-50 px-1 text-[10px] font-bold text-brand-800">{document.file_type.toUpperCase()}</span>
                    <span className="break-all text-sm font-semibold text-ink">{document.original_filename}</span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2 text-xs text-muted">
                    <span>{document.projectName}{pageCounts[document.id] != null ? ` · ${pageCounts[document.id]} ${pageCounts[document.id] === 1 ? 'page' : 'pages'}` : ''}</span>
                    <DocumentStatus status={document.processing_status} />
                  </span>
                </Link>
              </li>
            ))}
          </ul>}
          {!documents.length && (
            loading || projects.some((project) => !details[project.id]) ? <LoadingSpinner label="Loading recent documents" /> :
            <p className="p-5 text-sm text-muted">{projects.some((project) => details[project.id]?.documents === null) ? 'Recent documents are unavailable.' : 'Uploaded documents will appear here.'}</p>
          )}
        </div>
      </section>
      <CreateProjectModal open={modalOpen} onClose={() => setModalOpen(false)} onCreated={(project) => { addProject(project); setModalOpen(false); setToast('Project created.') }} />
      <ConfirmationDialog open={Boolean(deleteTarget)} title="Delete this project?" description={`“${deleteTarget?.name || ''}” will be permanently removed from your workspace.`} loading={deleting} onCancel={() => setDeleteTarget(null)} onConfirm={handleDelete} />
      <Toast message={toast} onClose={() => setToast('')} />
    </div>
  )
}
