import api from '../api/axios.js'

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
  async getProjectDocuments(projectId) {
    const { data } = await api.get(`/api/projects/${encodeURIComponent(projectId)}/documents/`)
    return data
  },
  async getDocument(documentId) {
    const { data } = await api.get(`/api/documents/${encodeURIComponent(documentId)}`)
    return data
  },
  async deleteDocument(documentId) {
    await api.delete(`/api/documents/${encodeURIComponent(documentId)}`)
  },
}
