import axios from 'axios'
import { tokenStorage } from './tokenStorage.js'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL,
  timeout: 15000,
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = tokenStorage.get()
  if (token && !['/api/auth/login', '/api/auth/register', '/api/auth/register/verify', '/api/auth/register/resend', '/api/auth/google'].includes(config.url)) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    const token = tokenStorage.get()
    if (error.response?.status === 401 && token && error.config?.headers?.Authorization === `Bearer ${token}`) {
      tokenStorage.clear()
      window.dispatchEvent(new Event('askcampus:unauthorized'))
    }
    return Promise.reject(error)
  },
)

export function getErrorMessage(error, fallback = 'Something went wrong. Please try again.') {
  if (!error.response) {
    if (['ECONNABORTED', 'ETIMEDOUT'].includes(error.code)) return 'This request timed out. Please try again.'
    return 'Unable to reach the server. Check your connection.'
  }
  const { status, data } = error.response
  const detail = data?.detail
  if ([429, 502, 503, 504].includes(status) && typeof detail === 'string' &&
      /^(Groq|Gemini|Ollama|The provider|Could not reach |The configured |Check the installed |Set OLLAMA_MODEL|A document summary|A quiz is already|Too many recent quizzes)/.test(detail)) {
    const delay = Number(error.response.headers?.['retry-after'])
    if (!(delay > 0)) return detail
    const wait = delay >= 60 ? Math.ceil(delay / 60) + ' min' : delay + ' sec'
    return detail + ' Retry in ' + wait + '.'
  }
  if (status === 429) return 'The service is temporarily busy. Please wait a moment and try again.'
  if (status === 502) return "We couldn't complete this request. Please try again."
  if (status === 504) return 'This request timed out. Please try again.'
  if (status === 401) return 'Your session has expired. Please sign in again.'
  if (status === 403) return 'You do not have permission to access this resource.'
  if (status === 404) return 'The requested resource could not be found.'
  if (status >= 500) return fallback
  if (typeof detail === 'string') return serviceMessage(detail, fallback)
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => typeof item === 'string' ? item : item?.msg)
      .filter((message) => typeof message === 'string' && message.trim())
    if (messages.length) return serviceMessage(messages.join(' '), fallback)
  }
  const message = data?.message || data?.error
  if (typeof message === 'string' && message.trim()) return serviceMessage(message, fallback)
  return fallback
}

export function serviceMessage(message, fallback) {
  return /\b(groq|ollama|openai|ai|traceback)\b|groq_|\bFile ".+", line \d+|<\/?(?:html|body|pre)\b/i.test(message)
    ? fallback : message
}

export default api
