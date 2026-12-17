import api from '../api/axios.js'
import { generate as generateRequest } from './generation.js'

export const projectService = {
  async askQuestion(projectId, payload, signal, onStage) {
    return generateRequest(
      `/api/projects/${encodeURIComponent(projectId)}/chat`,
      payload,
      signal, 200_000, onStage, payload.request_id,
    )
  },
  async listConversations(projectId, signal) {
    const { data } = await api.get(`/api/projects/${encodeURIComponent(projectId)}/conversations`, { signal })
    return data
  },
  async getConversationMessages(conversationId, signal) {
    const { data } = await api.get(`/api/conversations/${encodeURIComponent(conversationId)}/messages`, { signal })
    return data
  },
  async deleteConversation(conversationId, signal) {
    await api.delete(`/api/conversations/${encodeURIComponent(conversationId)}`, { signal })
  },
  async search(projectId, query, signal) {
    const { data } = await api.post(
      `/api/projects/${encodeURIComponent(projectId)}/search`,
      { query },
      { signal, timeout: 300_000 },
    )
    return data
  },
  async list(signal) {
    const { data } = await api.get('/api/projects/', { signal })
    return data
  },
  async get(projectId) {
    const { data } = await api.get(`/api/projects/${encodeURIComponent(projectId)}`)
    return data
  },
  async create(payload) {
    const { data } = await api.post('/api/projects/', payload)
    return data
  },
  async remove(projectId) {
    await api.delete(`/api/projects/${encodeURIComponent(projectId)}`)
  },
}
