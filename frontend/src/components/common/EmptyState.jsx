import { FolderOpen } from 'lucide-react'

export default function EmptyState({ title, description, action }) {
  return (
    <div className="flex min-h-72 flex-col items-center justify-center rounded-2xl border border-dashed border-line bg-surface px-6 py-12 text-center">
      <div className="mb-4 rounded-2xl bg-canvas p-3 text-muted"><FolderOpen size={24} /></div>
      <h3 className="text-base font-semibold text-ink">{title}</h3>
      <p className="mt-2 max-w-sm text-sm leading-6 text-muted">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}
