import { useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { getErrorMessage } from '../api/axios.js'
import { ErrorMessage } from '../components/common/Feedback.jsx'
import AuthLayout from '../components/layout/AuthLayout.jsx'
import { useAuth } from '../context/AuthContext.jsx'
import { authService } from '../services/authService.js'

export default function VerifyEmail() {
  const { verifyRegistration, loading, user } = useAuth()
  const { state } = useLocation()
  const navigate = useNavigate()
  const [now, setNow] = useState(Date.now)
  const [otp, setOtp] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [resent, setResent] = useState(false)
  const [unavailable, setUnavailable] = useState(false)
  const expired = unavailable || now >= state?.expiresAt

  useEffect(() => {
    if (expired) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [expired])

  if (loading) return null
  if (user) return <Navigate to="/dashboard" replace />
  if (!state?.registrationId) return <Navigate to="/register" replace />

  const seconds = Math.max(0, Math.ceil((state.resendAt - now) / 1000))

  async function submit(action) {
    if (busy || expired) return
    setError('')
    setBusy(action)
    try {
      if (action === 'verify') {
        await verifyRegistration(state.registrationId, otp)
      } else {
        const next = await authService.resendRegistration(state.registrationId)
        setOtp('')
        setResent(true)
        setNow(Date.now())
        navigate('/verify-email', { replace: true, state: next })
      }
    } catch (err) {
      const { status, data, headers } = err.response || {}
      if (status === 410) setUnavailable(true)
      else if (status === 429 && !headers?.['retry-after']) setError(data?.detail || 'Request a new code.')
      else setError(getErrorMessage(err, action === 'verify' ? 'Could not verify your code.' : 'Could not send a new code.'))
    } finally {
      setBusy('')
    }
  }

  return (
    <AuthLayout title="Verify your email">
      <p className="mt-4 text-sm text-muted" role="status">
        {expired ? 'This code has expired or is no longer available. Please register again.'
          : resent ? 'A new code was sent. It expires in five minutes.'
            : 'Enter the six-digit code sent to your email. It expires in five minutes.'}
      </p>
      {!expired && (
        <form className="mt-6 space-y-4" onSubmit={event => { event.preventDefault(); submit('verify') }}>
          <div>
            <label htmlFor="otp" className="field-label">Verification code</label>
            <input id="otp" inputMode="numeric" autoComplete="one-time-code" required
              className="text-input text-center text-xl tracking-widest" maxLength={6}
              value={otp} onChange={event => setOtp(event.target.value.replace(/[^0-9]/g, ''))} />
          </div>
          {error && <ErrorMessage>{error}</ErrorMessage>}
          <button type="submit" disabled={!!busy || otp.length !== 6} className="primary-button w-full py-3">
            {busy === 'verify' ? 'Verifying…' : 'Verify'}
          </button>
          <button type="button" disabled={!!busy || seconds > 0} onClick={() => submit('resend')}
            className="w-full text-sm font-semibold text-brand-700 disabled:text-muted">
            {busy === 'resend' ? 'Sending…' : seconds ? `Resend OTP in ${seconds}s` : 'Resend OTP'}
          </button>
        </form>
      )}
      <p className="mt-6 text-center text-sm">
        <Link className="font-semibold text-brand-700" to="/register" replace>Back to registration</Link>
      </p>
    </AuthLayout>
  )
}
