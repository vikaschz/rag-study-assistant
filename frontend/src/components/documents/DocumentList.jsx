import { CalendarDays, File, FileText, FileType, Presentation, Trash2 } from 'lucide-react'
import { formatFileSize } from './DocumentUpload.jsx'

const FILE_ICONS = {
  pdf: FileText,
  docx: FileType,
  pptx: Presentation,
  txt: File,
}

function formatUploadDate(value) {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Date unavailable'
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

export default function DocumentList({ documents, onDelete, deletingId }) {
  return (
    <div className="divide-y divide-slate-100 overflow-hidden rounded-2xl border border-line bg-white">
      {documents.map((document) => {
        const Icon = FILE_ICONS[document.file_type?.toLowerCase()] || File
        const isDeleting = deletingId === document.id
        return (
          <article key={document.id} className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:gap-4 sm:px-5">
            <div className="flex min-w-0 flex-1 items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-600"><Icon size={19} /></div>
              <div className="min-w-0 flex-1">
                <p className="break-words text-sm font-semibold text-ink" title={document.original_filename}>{document.original_filename}</p>
                <div className="mt-1 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-muted">
                  <span>{document.file_type?.toUpperCase()}</span>
                  <span aria-hidden="true">·</span>
                  <span>{formatFileSize(document.file_size)}</span>
                  <span aria-hidden="true">·</span>
                  <span className="inline-flex items-center gap-1"><CalendarDays size={12} /> {formatUploadDate(document.created_at)}</span>
                </div>
              </div>
            </div>
            <div className="flex items-center justify-between gap-3 pl-[52px] sm:justify-end sm:pl-0">
              <span className="inline-flex items-center rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700">
                {document.processing_status === 'uploaded' ? 'Uploaded' : document.processing_status}
              </span>
              <button
                type="button"
                onClick={() => onDelete(document)}
                disabled={Boolean(deletingId)}
                aria-label={`Delete ${document.original_filename}`}
                className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-2 text-xs font-medium text-slate-500 transition hover:bg-red-50 hover:text-red-600 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <Trash2 size={15} /> {isDeleting ? 'Deleting…' : 'Delete'}
              </button>
            </div>
          </article>
        )
      })}
    </div>
  )
}
