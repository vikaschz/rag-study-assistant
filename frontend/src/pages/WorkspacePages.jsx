import { useState } from 'react'
import { ArrowUpRight, CircleHelp, FileText, Folder, LogOut, MessageCircle, Moon, Search, UserRound } from 'lucide-react'
import { Link, useNavigate } from 'react-router-dom'
import { ErrorMessage } from '../components/common/Feedback.jsx'
import LoadingSpinner from '../components/common/LoadingSpinner.jsx'
import { isStudySource } from '../components/documents/DocumentList.jsx'
import usePageCounts from '../components/documents/usePageCounts.js'
import { useAuth } from '../context/AuthContext.jsx'
import { chatPath, useWorkspace } from '../context/WorkspaceContext.jsx'

function Directory({ title, children, rows, empty, pending, partial }) {
  const { loading, error, reload } = useWorkspace()
  return (
    <div className="page-shell">
      <h1 className="page-title mb-5">{title}</h1>
      {children}
      {error && <div className="mb-4"><ErrorMessage>{error}</ErrorMessage><button onClick={reload} className="mt-2 text-sm font-semibold text-brand-700 hover:underline">Try again</button></div>}
      {partial && <p role="status" className="mb-3 text-sm text-muted">Some project activity could not be loaded.</p>}
      {loading || pending ? <LoadingSpinner label={`Loading ${title.toLowerCase()}`} /> : rows.length ? (
        <ul className="surface divide-y divide-line">
          {rows.map(({ key, to, title: name, detail, icon: Icon }) => (
            <li key={key}>
              <Link to={to} className="flex items-center gap-3 rounded-xl px-4 py-4 hover:bg-brand-50">
                <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-brand-100 text-brand-700"><Icon size={17} /></span>
                <span className="min-w-0 flex-1"><span className="block break-words text-sm font-semibold text-ink">{name}</span>{detail && <span className="mt-0.5 block break-words text-xs text-muted">{detail}</span>}</span>
                <ArrowUpRight size={16} className="shrink-0 text-brand-700" />
              </Link>
            </li>
          ))}
        </ul>
      ) : !error && <p className="surface p-5 text-sm text-muted">{empty}</p>}
    </div>
  )
}

function chatRow(chat) {
  return { key: chat.id, to: chatPath(chat), title: chat.title, detail: chat.projectName, icon: MessageCircle }
}

export function History() {
  const { chats, projects, details } = useWorkspace()
  return <Directory title="Chat History" rows={chats.map(chatRow)} empty="Your saved conversations will appear here." pending={projects.some(({ id }) => !details[id])} partial={projects.some(({ id }) => details[id]?.chats === null)} />
}

export function Quizzes() {
  const { documents, projects, details } = useWorkspace()
  const failedPageCounts = usePageCounts(documents.filter((file) => file.processing_status === 'failed'))
  const rows = documents.filter((file) => isStudySource({ ...file, pageCount: failedPageCounts[file.id] }))
    .map((file) => ({ key: file.id, to: `/projects/${file.project_id}?tool=quiz&document=${file.id}`, title: file.original_filename, detail: file.projectName, icon: CircleHelp }))
  return <Directory title="Quizzes" rows={rows} empty="Upload a document with selectable text to generate a quiz." pending={projects.some(({ id }) => !details[id])} partial={projects.some(({ id }) => details[id]?.documents === null)} />
}

export function SearchWorkspace() {
  const [query, setQuery] = useState('')
  const { projects, details, documents, chats } = useWorkspace()
  const value = query.trim().toLocaleLowerCase()
  const rows = value ? [
    ...projects.map((project) => ({ key: project.id, to: `/projects/${project.id}`, title: project.name, detail: project.description, icon: Folder })),
    ...chats.map(chatRow),
    ...documents.map((file) => ({ key: file.id, to: `/projects/${file.project_id}?document=${file.id}`, title: file.original_filename, detail: file.projectName, icon: FileText })),
  ].filter(({ title, detail }) => `${title} ${detail || ''}`.toLocaleLowerCase().includes(value)) : []
  return (
    <Directory title="Search" rows={rows} empty={value ? 'No results found.' : 'Enter a project, document, or chat name.'} pending={Boolean(value) && projects.some(({ id }) => !details[id])} partial={Boolean(value) && projects.some(({ id }) => details[id]?.chats === null || details[id]?.documents === null)}>
      <div className="relative mb-4 max-w-xl">
        <Search size={17} className="pointer-events-none absolute left-3.5 top-3.5 text-muted" />
        <label htmlFor="workspace-search" className="sr-only">Search projects, documents, and chats</label>
        <input id="workspace-search" type="search" className="text-input pl-10" placeholder="Search projects, documents, and chats" value={query} onChange={(event) => setQuery(event.target.value)} />
      </div>
    </Directory>
  )
}

export function SettingsPage() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [darkMode, setDarkMode] = useState(() => document.documentElement.dataset.theme === 'dark')

  function changeAppearance() {
    const enabled = !darkMode
    const theme = enabled ? 'dark' : 'light'
    setDarkMode(enabled)
    document.documentElement.dataset.theme = theme
    try {
      window.localStorage.setItem('askcampus-theme', theme)
    } catch {
      // The appearance still applies for the current page.
    }
  }

  return (
    <div className="page-shell">
      <h1 className="page-title mb-5">Settings</h1>
      <section className="surface mb-4 max-w-xl p-5 sm:p-6" aria-labelledby="appearance-heading">
        <h2 id="appearance-heading" className="flex items-center gap-2 text-lg font-semibold text-ink"><Moon size={18} className="text-brand-700" aria-hidden="true" /> Appearance</h2>
        <button type="button" role="switch" aria-checked={darkMode} onClick={changeAppearance} className="mt-3 flex min-h-11 w-full items-center justify-between gap-4 rounded-lg text-left text-sm font-medium text-ink">
          Dark mode
          <span aria-hidden="true" className={`relative h-6 w-11 shrink-0 rounded-full transition-colors after:absolute after:left-0.5 after:top-0.5 after:size-5 after:rounded-full after:bg-white after:transition-transform motion-reduce:transition-none motion-reduce:after:transition-none ${darkMode ? 'bg-accent after:translate-x-5' : 'bg-switch-track'}`} />
        </button>
      </section>
      <section className="surface max-w-xl p-5 sm:p-6" aria-labelledby="account-heading">
        <h2 id="account-heading" className="flex items-center gap-2 text-lg font-semibold text-ink"><UserRound size={18} className="text-brand-700" /> Account</h2>
        <dl className="my-4 divide-y divide-line">
          <div className="grid gap-1 py-3 text-sm sm:grid-cols-[9rem_minmax(0,1fr)]"><dt className="text-muted">Username</dt><dd className="break-words font-medium text-ink">{user.username}</dd></div>
          <div className="grid gap-1 py-3 text-sm sm:grid-cols-[9rem_minmax(0,1fr)]"><dt className="text-muted">Email address</dt><dd className="break-words font-medium text-ink">{user.email}</dd></div>
        </dl>
        <button type="button" className="secondary-button" onClick={() => { logout(); navigate('/login', { replace: true }) }}><LogOut size={16} /> Sign out</button>
      </section>
    </div>
  )
}
