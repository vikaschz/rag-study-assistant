import { useEffect, useRef } from 'react'
import { AlertCircle, CheckCircle2, X } from 'lucide-react'

export function ErrorMessage({ children, onDismiss }) {
  return (
    <div role="alert" className="flex items-start gap-2.5 rounded-xl border border-danger-line bg-danger-soft px-3.5 py-3 text-sm text-danger-ink">
      <AlertCircle size={17} className="mt-0.5 shrink-0" />
      <span className="flex-1">{children}</span>
      {onDismiss && <button onClick={onDismiss} aria-label="Dismiss message" className="text-danger-ink hover:text-danger-ink"><X size={16} /></button>}
    </div>
  )
}

export function Toast({ message, onClose }) {
  const close = useRef(onClose)
  close.current = onClose
  useEffect(() => {
    if (!message) return
    const timeout = window.setTimeout(() => close.current?.(), 3500)
    return () => window.clearTimeout(timeout)
  }, [message])

  if (!message) return null
  return (
    <div role="status" className="fixed bottom-5 right-5 z-50 flex max-w-sm items-center gap-2.5 rounded-xl border border-success-line bg-surface px-4 py-3 text-sm font-medium text-ink shadow-soft">
      <CheckCircle2 size={18} className="shrink-0 text-success-ink" />
      <span className="flex-1">{message}</span>
      <button aria-label="Dismiss notification" onClick={onClose} className="text-muted hover:text-ink"><X size={16} /></button>
    </div>
  )
}
