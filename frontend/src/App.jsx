import { Navigate, Route, Routes, useParams } from 'react-router-dom'
import ProtectedRoute from './components/common/ProtectedRoute.jsx'
import LoadingSpinner from './components/common/LoadingSpinner.jsx'
import AppLayout from './components/layout/AppLayout.jsx'
import { useAuth } from './context/AuthContext.jsx'
import Dashboard from './pages/Dashboard.jsx'
import Login from './pages/Login.jsx'
import ProjectDetails from './pages/ProjectDetails.jsx'
import Register from './pages/Register.jsx'
import VerifyEmail from './pages/VerifyEmail.jsx'
import { History, Quizzes, SearchWorkspace, SettingsPage } from './pages/WorkspacePages.jsx'

function HomeRedirect() {
  const { user, loading } = useAuth()
  if (loading) return <LoadingSpinner fullPage label="Loading AskCampus" />
  return <Navigate to={user ? '/dashboard' : '/login'} replace />
}

function ProjectRoute() {
  const { projectId } = useParams()
  return <ProjectDetails key={projectId} projectId={projectId} />
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<HomeRedirect />} />
      <Route path="/login" element={<Login />} />
      <Route path="/register" element={<Register />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route element={<ProtectedRoute />}>
        <Route element={<AppLayout />}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/projects/:projectId" element={<ProjectRoute />} />
          <Route path="/search" element={<SearchWorkspace />} />
          <Route path="/history" element={<History />} />
          <Route path="/quizzes" element={<Quizzes />} />
          <Route path="/settings" element={<SettingsPage />} />
        </Route>
      </Route>
      <Route path="*" element={<HomeRedirect />} />
    </Routes>
  )
}
