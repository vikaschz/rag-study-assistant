import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { getErrorMessage } from '../api/axios.js'
import { documentService } from '../services/documentService.js'
import { projectService } from '../services/projectService.js'

const WorkspaceContext = createContext(null)

export function WorkspaceProvider({ children }) {
  const [projects, setProjects] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)
  const [details, setDetails] = useState({})
  const [detailRevisions, setDetailRevisions] = useState({})

  const reload = useCallback(() => setRevision((current) => current + 1), [])
  const refreshProject = useCallback((id) => {
    setDetailRevisions((current) => ({ ...current, [id]: (current[id] || 0) + 1 }))
  }, [])
  const updateDetails = useCallback((id, data) => {
    setDetails((current) => ({ ...current, [id]: data }))
  }, [])
  const addProject = (project) => setProjects((current) => [project, ...current])
  const removeProject = (id) => setProjects((current) => current.filter((project) => project.id !== id))

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setError('')
    projectService.list(controller.signal)
      .then((data) => { if (!controller.signal.aborted) setProjects(data) })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(getErrorMessage(failure, 'Could not load your projects.'))
      })
      .finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [revision])

  const documents = projects.flatMap((project) =>
    (details[project.id]?.documents || []).map((document) => ({ ...document, projectName: project.name })))
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
  const chats = projects.flatMap((project) =>
    (details[project.id]?.chats || []).map((chat) => ({ ...chat, projectName: project.name })))
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))

  return (
    <WorkspaceContext.Provider value={{ projects, details, documents, chats, loading, error, reload, addProject, removeProject, refreshProject }}>
      {projects.map(({ id }) => (
        <ProjectActivity key={id} id={id} revision={detailRevisions[id] || 0} update={updateDetails} />
      ))}
      {children}
    </WorkspaceContext.Provider>
  )
}

function ProjectActivity({ id, revision, update }) {
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    Promise.allSettled([
      documentService.getProjectDocuments(id, signal),
      projectService.listConversations(id, signal),
    ]).then(([documentResult, chatResult]) => {
      if (signal.aborted) return
      update(id, {
        documents: documentResult.status === 'fulfilled' ? documentResult.value : null,
        chats: chatResult.status === 'fulfilled' ? chatResult.value : null,
      })
    })
    return () => controller.abort()
  }, [id, revision, update])
  return null
}

export function useWorkspace() {
  return useContext(WorkspaceContext)
}

export function chatPath(chat) {
  return `/projects/${chat.project_id}?conversation=${encodeURIComponent(chat.id)}`
}
