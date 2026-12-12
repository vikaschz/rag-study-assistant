import { ArrowUpRight, FileText, Folder, Trash2 } from 'lucide-react'
import { Link } from 'react-router-dom'

export function activityDate(value) {
  const date = new Date(value)
  if (date.toDateString() === new Date().toDateString()) return 'Today'
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

export default function ProjectCard({ project, activity, documentCount, onDelete }) {
  return (
    <article className="surface group flex flex-col p-4 transition-colors hover:border-brand-500/40 sm:p-5">
      <div className="flex items-start justify-between">
        <span className="grid size-10 place-items-center rounded-xl bg-brand-100 text-brand-700"><Folder size={19} aria-hidden="true" /></span>
        <button type="button" aria-label={`Delete ${project.name}`} title="Delete project" onClick={() => onDelete(project)} className="icon-button hover:bg-danger-soft hover:text-danger-ink"><Trash2 size={16} /></button>
      </div>
      <h3 className="mt-4 font-semibold text-ink">
        <Link to={`/projects/${project.id}`} className="flex items-center justify-between gap-2 rounded hover:text-brand-700"><span className="break-words [overflow-wrap:anywhere]">{project.name}</span><ArrowUpRight size={15} className="shrink-0 text-brand-700" aria-hidden="true" /></Link>
      </h3>
      <p className="mb-4 mt-1 line-clamp-2 text-sm text-muted">{project.description || 'No description'}</p>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5"><FileText size={14} aria-hidden="true" />{documentCount == null ? 'Documents unavailable' : `${documentCount} ${documentCount === 1 ? 'document' : 'documents'}`}</span>
        <span aria-label={`Last activity ${activityDate(activity)}`}>{activityDate(activity)}</span>
      </div>
    </article>
  )
}
