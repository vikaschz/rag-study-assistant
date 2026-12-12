import { CircleHelp, Folder, LogOut, MessageCircle, Search, Settings, X } from 'lucide-react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { chatPath, useWorkspace } from '../../context/WorkspaceContext.jsx'
import Brand from './Brand.jsx'

export default function Sidebar({ user, open, onClose, onLogout }) {
  const { chats } = useWorkspace()
  const { pathname, search } = useLocation()
  const quizOpen = new URLSearchParams(search).get('tool') === 'quiz'
  const navClass = (active) => `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium ${active ? 'bg-brand-100 text-brand-800' : 'text-muted hover:bg-canvas hover:text-ink'}`
  return (
    <>
      {open && <button aria-label="Close navigation" className="fixed inset-0 z-30 bg-slate-950/35 lg:hidden" onClick={onClose} />}
      <aside id="app-sidebar" className={`fixed inset-y-0 left-0 z-40 flex w-56 flex-col border-r border-line bg-surface p-4 lg:visible lg:w-52 lg:translate-x-0 ${open ? 'visible translate-x-0' : 'invisible -translate-x-full'}`}>
        <div className="flex items-center justify-between px-1 pb-5">
          <Brand onClick={onClose} />
          <button type="button" className="icon-button lg:hidden" onClick={onClose} aria-label="Close menu"><X size={18} /></button>
        </div>
        <nav className="space-y-1" aria-label="Main navigation">
          <NavLink to="/search" className={({ isActive }) => `${navClass(isActive)} mb-4 border border-line bg-canvas`} onClick={onClose}><Search size={17} /> Search</NavLink>
          <Link to="/dashboard" aria-current={pathname === '/dashboard' ? 'page' : undefined} className={navClass(pathname === '/dashboard' || (pathname.startsWith('/projects/') && !quizOpen))} onClick={onClose}><Folder size={17} /> Projects</Link>
          <NavLink to="/history" className={({ isActive }) => navClass(isActive)} onClick={onClose}><MessageCircle size={17} /> Chat History</NavLink>
          <NavLink to="/quizzes" className={({ isActive }) => navClass(isActive || quizOpen)} onClick={onClose}><CircleHelp size={17} /> Quizzes</NavLink>
          <NavLink to="/settings" className={({ isActive }) => navClass(isActive)} onClick={onClose}><Settings size={17} /> Settings</NavLink>
        </nav>
        <section className="mt-7 min-h-0 flex-1 overflow-y-auto" aria-labelledby="recent-chats">
          <h2 id="recent-chats" className="px-3 text-xs font-semibold uppercase tracking-wide text-muted">Recent chats</h2>
          {chats.length ? (
            <ul className="mt-2">
              {chats.slice(0, 5).map((chat) => (
                <li key={chat.id}><Link to={chatPath(chat)} onClick={onClose} title={chat.title} className="block truncate rounded-lg px-3 py-2 text-sm text-muted hover:bg-canvas hover:text-ink">{chat.title}</Link></li>
              ))}
            </ul>
          ) : <p className="mt-3 px-3 text-xs text-muted">No recent chats.</p>}
        </section>
        <div className="mt-4 flex items-center gap-2 rounded-xl border border-line px-2.5 py-2.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-teal-soft text-sm font-bold uppercase text-teal-ink" aria-hidden="true">{user.username.slice(0, 1)}</span>
          <Link to="/settings" onClick={onClose} className="min-w-0 flex-1"><span className="block truncate text-sm font-semibold text-ink">{user.username}</span><span className="block text-xs text-muted">Account</span></Link>
          <button type="button" className="icon-button shrink-0" onClick={onLogout} aria-label="Sign out" title="Sign out"><LogOut size={16} /></button>
        </div>
      </aside>
    </>
  )
}
