import axios from 'axios'
import { tokenStorage } from './tokenStorage.js'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 15000,
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = tokenStorage.get()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && tokenStorage.get()) {
      tokenStorage.clear()
      window.dispatchEvent(new Event('askcampus:unauthorized'))
    }
    return Promise.reject(error)
  },
)

export function getErrorMessage(error, fallback = 'Something went wrong. Please try again.') {
  if (!error.response) return 'Could not reach the server. Check your connection and try again.'
  const detail = error.response.data?.detail
  if (typeof detail === 'string') return serviceMessage(detail, fallback)
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => typeof item === 'string' ? item : item?.msg).filter(Boolean)
    if (messages.length) return serviceMessage(messages.join(' '), fallback)
  }
  const message = error.response.data?.message || error.response.data?.error
  if (typeof message === 'string' && message.trim()) return serviceMessage(message, fallback)
  return `${fallback} (HTTP ${error.response.status})`
}

export function serviceMessage(message, fallback) {
  return /\b(groq|ollama|openai|ai)\b|groq_/i.test(message) ? fallback : message
}

export default api
