import { useState } from 'react'
import { ArrowRight, Eye, EyeOff, UserRound } from 'lucide-react'
import { Link, Navigate, useNavigate } from 'react-router-dom'
import AuthLayout from '../components/layout/AuthLayout.jsx'
import { getErrorMessage } from '../api/axios.js'
import { ErrorMessage } from '../components/common/Feedback.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { authService } from '../services/authService.js'

export default function Register() {
  const { user, loading: authLoading } = useAuth()
  const navigate = useNavigate()
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (authLoading) return null
  if (user) return <Navigate to="/dashboard" replace />

  async function handleSubmit(event) {
    event.preventDefault()
    if (busy) return
    setError('')
    const cleanUsername = username.trim()
    if (cleanUsername.length < 3 || cleanUsername.length > 50 || !/^[A-Za-z0-9_.-]+$/.test(cleanUsername)) {
      setError('Username must be 3–50 characters and use only letters, numbers, dots, dashes, or underscores.'); return
    }
    if (!/^\S+@\S+\.\S+$/.test(email.trim())) { setError('Enter a valid email address.'); return }
    if (password.length < 8 || password.length > 128) { setError('Password must be between 8 and 128 characters.'); return }
    if (password !== confirmPassword) { setError('The passwords do not match.'); return }
    setBusy(true)
    try {
      await authService.register({ username: cleanUsername, email: email.trim(), password })
      navigate('/login', { replace: true, state: { registered: true } })
    } catch (requestError) {
      setError(getErrorMessage(requestError, 'Could not create your account.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title="Create your account">
      <div className="mt-6">{error && <ErrorMessage onDismiss={() => setError('')}>{error}</ErrorMessage>}</div>
      <form onSubmit={handleSubmit} noValidate className="mt-5 space-y-4">
        <div><label htmlFor="username" className="field-label">Username</label><div className="relative"><UserRound size={17} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-muted"/><input id="username" autoComplete="username" maxLength={50} className="text-input pl-10" value={username} onChange={(event) => setUsername(event.target.value)} placeholder="Choose a username" /></div></div>
        <div><label htmlFor="register-email" className="field-label">Email address</label><input id="register-email" type="email" autoComplete="email" className="text-input" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com" /></div>
        <div><label htmlFor="register-password" className="field-label">Password</label><div className="relative"><input id="register-password" type={showPassword ? 'text' : 'password'} autoComplete="new-password" className="text-input pr-11" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="At least 8 characters"/><button type="button" aria-label={showPassword ? 'Hide password' : 'Show password'} onClick={() => setShowPassword(!showPassword)} className="absolute right-3.5 top-1/2 -translate-y-1/2 text-muted hover:text-ink">{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></div>
        <div><label htmlFor="confirm-password" className="field-label">Confirm password</label><input id="confirm-password" type={showPassword ? 'text' : 'password'} autoComplete="new-password" className="text-input" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} placeholder="Re-enter your password" /></div>
        <button className="primary-button mt-2 w-full py-3" disabled={busy}>{busy ? 'Creating account…' : <>Create account <ArrowRight size={16} /></>}</button>
      </form>
      <p className="mt-6 text-center text-sm text-muted">Already have an account? <Link to="/login" className="font-semibold text-brand-700 hover:text-brand-800">Sign in</Link></p>
    </AuthLayout>
  )
}
