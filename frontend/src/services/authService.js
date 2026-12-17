import api from '../api/axios.js'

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
    const { data } = await api.post('/api/auth/register', payload)
    return data
  },
  async me() {
    const { data } = await api.get('/api/auth/me')
    return data
  },
}
