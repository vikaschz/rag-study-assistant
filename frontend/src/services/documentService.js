import api from '../api/axios.js'
import { generate as generateRequest } from './generation.js'

export const documentService = {
  async uploadDocument(projectId, file, onUploadProgress) {
    const formData = new FormData()
    formData.append('file', file)
    const { data } = await api.post(
      `/api/projects/${encodeURIComponent(projectId)}/documents/`,
      formData,
      {
        headers: { 'Content-Type': 'multipart/form-data' },
        onUploadProgress,
        timeout: 300_000,
      },
    )
    return data
  },
  async getProjectDocuments(projectId, signal) {
    const { data } = await api.get(`/api/projects/${encodeURIComponent(projectId)}/documents/`, { signal })
    return data
  },
  async getPages(documentId, signal) {
    const { data } = await api.get(`/api/documents/${encodeURIComponent(documentId)}/pages/`, { signal })
    return data
  },
  async getDocument(documentId) {
    const { data } = await api.get(`/api/documents/${encodeURIComponent(documentId)}`)
    return data
  },
  async summarizeDocument(documentId, format, signal, onStage, startSegment = 0) {
    return generateRequest(
      `/api/documents/${encodeURIComponent(documentId)}/summary`,
      format === 'detailed' ? { format, start_segment: startSegment } : { format },
      signal, 210_000, onStage,
    )
  },
  async deleteDocument(documentId) {
    await api.delete(`/api/documents/${encodeURIComponent(documentId)}`)
  },
  async generateExamAnswer(documentId, question, marks, signal, onStage) {
    return generateRequest(
      `/api/documents/${encodeURIComponent(documentId)}/exam-answer`,
      { question, marks },
      signal, 110_000, onStage,
    )
  },
}
