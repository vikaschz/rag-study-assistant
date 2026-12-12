const STATUS = {
  completed: ['Ready', 'bg-success-soft text-success-ink'],
  failed: ['Failed', 'bg-danger-soft text-danger-ink'],
  processing: ['Processing', 'bg-brand-100 text-brand-800'],
  uploaded: ['Uploaded', 'bg-canvas text-ink'],
}

export default function DocumentStatus({ status }) {
  const [label, color] = STATUS[status] || ['Status unavailable', 'bg-canvas text-ink']
  return <span className={`inline-flex shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-xs font-medium ${color}`}><span className="size-1.5 rounded-full bg-current" aria-hidden="true" />{label}</span>
}
