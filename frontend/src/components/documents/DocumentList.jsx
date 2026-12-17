import { unit } from '../sourceLabel.js'
import { FileText, Trash2 } from 'lucide-react'
import { serviceMessage } from '../../api/axios.js'
import DocumentStatus from './DocumentStatus.jsx'

export function isStudySource(document) {
  return document.processing_status === 'completed' || (document.processing_status === 'failed' && document.pageCount > 0)
}

export default function DocumentList({ documents, selected, onSelect, focusedId, onOpenPage, onDelete, deletingId }) {
  return (
    <ul className="mt-3 space-y-2">
      {documents.map((document) => {
        const name = document.original_filename
        const checked = selected.includes(document.id)
        const failed = document.processing_status === 'failed'

        return (
          <li key={document.id} className={`rounded-xl border p-2.5 ${failed ? 'border-danger-line bg-danger-soft/60' : checked ? 'border-brand-100 bg-brand-50' : 'border-line bg-surface'} ${focusedId === document.id ? 'ring-1 ring-brand-500' : ''}`}>
            <div className="flex items-start gap-2">
              <label className={`flex min-w-0 flex-1 gap-2 ${isStudySource(document) ? 'cursor-pointer' : ''}`}>
                <input type="checkbox" checked={checked} disabled={!isStudySource(document)} onChange={() => onSelect(document.id)} aria-label={`Select ${name} for study tools`} className="mt-1 size-3.5 shrink-0" />
                <span className="min-w-0">
                  <span className="block break-words text-sm font-semibold text-ink [overflow-wrap:anywhere]">{name}</span>
                  <span className="mt-1 flex flex-wrap items-center gap-1.5">
                    <DocumentStatus status={document.processing_status} />
                    {document.pageCount != null && <span className="text-xs text-muted">{document.pageCount} {unit({ filename: name })}{document.pageCount === 1 ? '' : 's'}</span>}
                  </span>
                </span>
              </label>
              <button type="button" onClick={() => onDelete(document)} disabled={Boolean(deletingId)} aria-label={`Delete ${name}`} title="Delete document" className="icon-button -mr-1 -mt-1 p-1.5 hover:bg-danger-soft hover:text-danger-ink"><Trash2 size={15} /></button>
            </div>
            {failed && <p className="mt-2 break-words text-xs leading-5 text-danger-ink">{serviceMessage(document.processing_error || 'Could not process this document.', 'Could not process this document.')}</p>}
            {document.pageCount > 0 && (
              <button type="button" className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-brand-800 hover:underline" onClick={() => onOpenPage({ document_id: document.id, filename: name, page_number: 1 })}><FileText size={13} /> View text</button>
            )}
          </li>
        )
      })}
    </ul>
  )
}
