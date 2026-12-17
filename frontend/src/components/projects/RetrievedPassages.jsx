import { useEffect, useRef } from 'react'
import { label } from '../sourceLabel.js'
import { ArrowUpRight, FileSearch } from 'lucide-react'

export default function RetrievedPassages({ message, onOpenPage }) {
  const sources = [...(message?.sources || [])]
  const cited = new Set(message?.cited_source_ids || [])
  sources.sort((a, b) => Number(cited.has(b.source_id)) - Number(cited.has(a.source_id)))
  const selected = useRef(null)
  useEffect(() => {
    selected.current?.scrollIntoView({ block: 'nearest' })
  }, [message])
  return (
    <aside id="passages" className="surface min-w-0 scroll-mt-20 p-4 min-[1150px]:h-full min-[1150px]:min-h-[34rem]" aria-labelledby="passages-heading">
      <h2 id="passages-heading" className="font-semibold text-ink">Retrieved passages</h2>
      {message && <p className="mt-1 text-xs text-muted">{sources.length} passages · {sources.filter((source) => cited.has(source.source_id)).length} used in the answer</p>}
      {sources.length ? (
        <ul className="mt-4 space-y-3">
          {sources.map((source) => (
            <li key={source.source_id} ref={message.selected === source.source_id ? selected : null}
              className={`rounded-xl border border-line p-3 ${message.selected === source.source_id ? 'ring-2 ring-brand-600' : ''}`}>
              <div className="flex items-start justify-between gap-2">
                <p className="min-w-0 break-words text-xs font-semibold text-ink [overflow-wrap:anywhere]">{source.filename}</p>
                <span className="citation shrink-0">{label(source, true)}</span>
              </div>
              {Number.isFinite(source.similarity) ? (
                <div className="mt-2 flex items-center gap-2">
                  <meter min={0} max={1} value={Math.max(0, Math.min(1, source.similarity))} aria-label="Relevance score" className="relevance-meter h-2 min-w-0 flex-1" />
                  <span className="font-mono text-xs font-semibold text-teal-ink">{source.similarity.toFixed(2)}</span>
                </div>
              ) : <p className="mt-2 text-xs text-muted">Previous page context</p>}
              {cited.has(source.source_id) && <span className="mt-2 inline-block text-xs font-medium text-teal-ink">Used in answer</span>}
              {source.excerpt.length > 140 ? (
                <details className="group mt-2 text-xs leading-5 text-ink">
                  <summary className="cursor-pointer break-words">
                    <span className="group-open:hidden">{source.excerpt.slice(0, 140).trimEnd()}…</span>
                    <span className="hidden font-medium text-brand-800 group-open:inline">Full excerpt</span>
                  </summary>
                  <p className="mt-1 whitespace-pre-wrap break-words">{source.excerpt}</p>
                </details>
              ) : <p className="mt-2 whitespace-pre-wrap break-words text-xs leading-5 text-ink">{source.excerpt}</p>}
              <button type="button" onClick={() => onOpenPage(source)} className="mt-2 inline-flex items-center gap-1 rounded text-xs font-semibold text-brand-800 hover:underline">Open {label(source)} <ArrowUpRight size={13} /></button>
            </li>
          ))}
        </ul>
      ) : (
        <div className="mt-4 rounded-xl bg-canvas p-4">
          <FileSearch size={19} className="text-brand-700" aria-hidden="true" />
          <p className="mt-2 text-sm leading-5 text-muted">{message ? 'No passages were retrieved for this answer.' : 'Passages will appear here after an answer. Select a citation to open its page.'}</p>
        </div>
      )}
    </aside>
  )
}
