import { label } from '../sourceLabel.js'
import { useEffect, useRef, useState } from 'react'
import { Search } from 'lucide-react'
import { getErrorMessage } from '../../api/axios.js'
import { projectService } from '../../services/projectService.js'
import { ErrorMessage } from '../common/Feedback.jsx'
import LoadingSpinner from '../common/LoadingSpinner.jsx'

export default function ProjectSearch({ projectId }) {
  const [query, setQuery] = useState('')
  const [results, setResults] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const activeRequest = useRef(null)

  useEffect(() => () => activeRequest.current?.abort(), [])

  async function handleSearch(event) {
    event.preventDefault()
    if (loading || !query.trim()) return
    const controller = new AbortController()
    activeRequest.current = controller
    setLoading(true)
    setError('')
    setResults(null)
    try {
      const data = await projectService.search(projectId, query.trim(), controller.signal)
      setResults(data.results)
    } catch (requestError) {
      if (!controller.signal.aborted) {
        setError(getErrorMessage(requestError, 'Could not search this project.'))
      }
    } finally {
      if (!controller.signal.aborted) setLoading(false)
    }
  }

  return (
    <section className="min-w-0" aria-labelledby="search-heading">
      <h2 id="search-heading" className="text-lg font-semibold text-ink">Search document text</h2>
      <form className="my-4 flex flex-col gap-2 sm:flex-row" onSubmit={handleSearch}>
        <label className="sr-only" htmlFor="document-search">Search query</label>
        <input
          id="document-search"
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          maxLength={512}
          required
          placeholder="Enter a concept or question"
          className="min-w-0 flex-1 rounded-xl border border-line px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-brand-500"
        />
        <button type="submit" className="primary-button" disabled={loading || !query.trim()}>
          <Search size={16} /> Search
        </button>
      </form>
      {loading && <LoadingSpinner label="Searching documents" />}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {results?.length === 0 && <p className="text-sm text-muted" role="status">No indexed text found.</p>}
      {results?.length > 0 && (
        <ul className="space-y-3" aria-label="Search results">
          {results.map((result) => (
            <li key={result.chunk_id} className="rounded-xl border border-line bg-surface p-4">
              <p className="break-words text-sm font-semibold text-ink">{result.document_name}</p>
              <p className="mt-1 text-xs text-muted">
                {label(result)} · Similarity {result.similarity_score.toFixed(2)}
              </p>
              <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6 text-ink">{result.chunk_text}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
