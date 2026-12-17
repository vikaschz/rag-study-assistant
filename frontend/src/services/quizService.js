import api from '../api/axios.js'
import { generate as generateRequest } from './generation.js'

export const quizService = {
  async generate(documentId, payload, signal, onStage, requestId) {
    return generateRequest(
      `/api/documents/${encodeURIComponent(documentId)}/quiz`,
      payload,
      signal, 165_000, onStage, requestId,
    )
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
