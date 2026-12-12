import { useRef, useState } from 'react'
import { FileUp, Upload, X } from 'lucide-react'
import { getErrorMessage } from '../../api/axios.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import { documentService } from '../../services/documentService.js'

const MAX_FILE_SIZE = 20 * 1024 * 1024
const ACCEPTED_EXTENSIONS = ['.pdf', '.docx', '.pptx', '.txt']

export function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export default function DocumentUpload({ projectId, onUploaded }) {
  const inputRef = useRef(null)
  const [file, setFile] = useState(null)
  const [error, setError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [dragging, setDragging] = useState(false)

  function selectFile(candidate) {
    if (uploading || !candidate) return
    setError('')
    if (candidate.size === 0) {
      setFile(null)
      setError('Empty files cannot be uploaded.')
      return
    }
    const extension = `.${candidate.name.split('.').pop()}`.toLowerCase()
    if (!ACCEPTED_EXTENSIONS.includes(extension)) {
      setFile(null)
      setError('Choose a PDF, DOCX, PPTX, or TXT file.')
      return
    }
    if (candidate.size > MAX_FILE_SIZE) {
      setFile(null)
      setError('The file must be 20 MB or smaller.')
      return
    }
    setFile(candidate)
    setProgress(0)
  }

  function handleInputChange(event) {
    selectFile(event.target.files?.[0])
    event.target.value = ''
  }

  async function handleUpload() {
    if (!file || uploading) return
    setError('')
    setUploading(true)
    setProgress(0)
    try {
      const document = await documentService.uploadDocument(projectId, file, (event) => {
        if (event.total) setProgress(Math.round((event.loaded / event.total) * 100))
      })
      setFile(null)
      setProgress(100)
      await onUploaded(document)
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not upload this document.'))
    } finally {
      setUploading(false)
    }
  }

  return (
    <div>
      <div
        onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
        onDragEnter={(event) => { event.preventDefault(); setDragging(true) }}
        onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false) }}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          selectFile(event.dataTransfer.files?.[0])
        }}
        className={`rounded-xl border border-dashed px-2 py-4 text-center transition ${dragging ? 'border-brand-500 bg-brand-50' : 'border-brand-500/40 bg-brand-50'}`}
      >
        <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-surface text-brand-600 shadow-sm"><FileUp size={20} /></div>
        <p className="mt-3 text-sm font-semibold text-ink">Drop a document here</p>
        <p className="mt-1 text-xs text-muted">PDF, DOCX, PPTX, or TXT · up to 20 MB</p>
        <input ref={inputRef} type="file" accept=".pdf,.docx,.pptx,.txt" className="hidden" onChange={handleInputChange} />
        <button type="button" className="mt-2 rounded text-xs font-semibold text-brand-800 underline underline-offset-2" onClick={() => inputRef.current?.click()} disabled={uploading}>
          Browse files
        </button>
      </div>

      {error && <div className="mt-4"><ErrorMessage onDismiss={() => setError('')}>{error}</ErrorMessage></div>}

      {file && (
        <div className="mt-4 rounded-xl border border-line bg-surface p-3 sm:p-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-brand-50 text-brand-600"><Upload size={17} /></div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium text-ink" title={file.name}>{file.name}</p>
              <p className="mt-0.5 text-xs text-muted">{formatFileSize(file.size)}</p>
            </div>
            {!uploading && <button type="button" aria-label="Remove selected file" onClick={() => setFile(null)} className="rounded-lg p-2 text-muted hover:bg-canvas hover:text-ink"><X size={16} /></button>}
          </div>
          {uploading && (
            <div className="mt-3" aria-live="polite">
              <div className="mb-1.5 flex justify-between text-xs text-muted"><span>{progress === 100 ? 'Processing document…' : 'Uploading…'}</span><span>{progress}%</span></div>
              <div className="h-1.5 overflow-hidden rounded-full bg-canvas" role="progressbar" aria-label="Upload progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow={progress}>
                <div className="h-full rounded-full bg-accent transition-[width]" style={{ width: `${progress}%` }} />
              </div>
            </div>
          )}
        </div>
      )}

      {file && <button type="button" className="primary-button mt-3 w-full" onClick={handleUpload} disabled={uploading}>
        {uploading ? 'Uploading…' : 'Upload document'}
      </button>}
    </div>
  )
}
