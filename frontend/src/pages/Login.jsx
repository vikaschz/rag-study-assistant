import { useState } from 'react'
import { ArrowRight, Eye, EyeOff, LockKeyhole, Mail } from 'lucide-react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import AuthLayout from '../components/layout/AuthLayout.jsx'
import { getErrorMessage } from '../api/axios.js'
import { ErrorMessage } from '../components/common/Feedback.jsx'
import { useAuth } from '../context/AuthContext.jsx'

export default function Login() {
  const { login, user, loading: authLoading } = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [success] = useState(location.state?.registered ? 'Your account is ready. Sign in to continue.' : '')

  if (authLoading) return null
  if (user) return <Navigate to={location.state?.from || '/dashboard'} replace />

  async function handleSubmit(event) {
    event.preventDefault()
    if (busy) return
    setError('')
    if (!email.trim() || !/^\S+@\S+\.\S+$/.test(email.trim())) { setError('Enter a valid email address.'); return }
    if (!password) { setError('Enter your password.'); return }
    setBusy(true)
    try {
      await login(email.trim(), password)
      navigate(location.state?.from || '/dashboard', { replace: true })
    } catch (requestError) {
      setError(requestError.response?.status === 401 ? 'That email and password do not match.' : getErrorMessage(requestError, 'Could not sign in.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Sign in">
      <div className="mt-4 space-y-3">{success && <p role="status" className="rounded-xl border border-success-line bg-success-soft px-3.5 py-3 text-sm text-success-ink">{success}</p>}{error && <ErrorMessage>{error}</ErrorMessage>}</div>
      <form onSubmit={handleSubmit} className="mt-6 space-y-5" noValidate>
        <div><label htmlFor="email" className="field-label">Email address</label><div className="relative"><Mail size={17} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted"/><input id="email" type="email" autoComplete="email" className="text-input pl-10" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" /></div></div>
        <div><label htmlFor="password" className="field-label">Password</label><div className="relative"><LockKeyhole size={17} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted"/><input id="password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" className="text-input px-10" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password"/><button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword(!showPassword)} className="absolute right-3.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></div>
        <button className="primary-button w-full py-3" disabled={busy}>{busy ? 'Signing in…' : <>Sign in <ArrowRight size={16} /></>}</button>
      </form>
      <p className="mt-7 text-center text-sm text-muted">New to AskCampus? <Link to="/register" className="font-semibold text-brand-700 hover:text-brand-800">Create an account</Link></p>
    </AuthLayout>
  )
}
