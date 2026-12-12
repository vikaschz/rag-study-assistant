import { Menu } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext.jsx'
import { WorkspaceProvider } from '../../context/WorkspaceContext.jsx'
import Brand from './Brand.jsx'
import Sidebar from './Sidebar.jsx'

export default function AppLayout() {
  const [menuOpen, setMenuOpen] = useState(false)
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const handleLogout = () => { logout(); navigate('/login', { replace: true }) }

  useEffect(() => { setMenuOpen(false) }, [location.key])
  useEffect(() => {
    if (!menuOpen) return
    const close = (event) => { if (event.key === 'Escape') setMenuOpen(false) }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [menuOpen])

  return (
    <WorkspaceProvider key={user.id}>
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-lg focus:bg-surface focus:p-3">Skip to content</a>
      <Sidebar user={user} open={menuOpen} onClose={() => setMenuOpen(false)} onLogout={handleLogout} />
      <div className="min-h-screen lg:pl-52">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-line bg-surface px-4 lg:hidden">
          <button type="button" className="icon-button" onClick={() => setMenuOpen(true)} aria-label="Open navigation" aria-expanded={menuOpen} aria-controls="app-sidebar"><Menu size={21} /></button>
          <Brand />
        </header>
        <main id="main-content" tabIndex={-1}><Outlet /></main>
      </div>
    </WorkspaceProvider>
  )
}
