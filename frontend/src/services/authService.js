import api from '../api/axios.js'

function challenge({ registration_id, expires_in, resend_in }) {
  const now = Date.now()
  return { registrationId: registration_id, expiresAt: now + expires_in * 1000, resendAt: now + resend_in * 1000 }
}

export const authService = {
  async googleLogin(credential) {
    const { data } = await api.post('/api/auth/google', { credential })
    return data
  },
  async login(email, password) {
    const { data } = await api.post('/api/auth/login', { email, password })
    return data
  },
  async register(payload) {
    const { data } = await api.post('/api/auth/register', payload, { timeout: 45000 })
    return challenge(data)
  },
  async resendRegistration(registrationId) {
    const { data } = await api.post('/api/auth/register/resend', { registration_id: registrationId }, { timeout: 45000 })
    return challenge(data)
  },
  async verifyRegistration(registrationId, otp) {
    const { data } = await api.post('/api/auth/register/verify', { registration_id: registrationId, otp })
    return data
  },
  async me() {
    const { data } = await api.get('/api/auth/me')
    return data
  },
}
