import api from '../api/axios.js'

export const quizService = {
  async generate(documentId, payload, signal) {
    const { data } = await api.post(
      `/api/documents/${encodeURIComponent(documentId)}/quiz`,
      payload,
      { signal, timeout: 165_000 },
    )
    return data
  },
  async get(quizId, signal) {
    const { data } = await api.get(`/api/quizzes/${encodeURIComponent(quizId)}`, { signal })
    return data
  },
  async submit(quizId, answers, signal) {
    const { data } = await api.post(
      `/api/quizzes/${encodeURIComponent(quizId)}/submit`,
      { answers },
      { signal },
    )
    return data
  },
}
