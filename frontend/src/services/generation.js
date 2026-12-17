import api from '../api/axios.js'

// Poll only while a generation is outstanding. A lost progress update must never retry the POST.
export async function generate(url, payload, signal, timeout, onStage, id = crypto.randomUUID()) {
  const progress = new AbortController()
  async function check() {
    try {
      const { data } = await api.get('/api/generation/' + id, { signal: progress.signal, timeout: 4000 })
      if (data.stage && !signal.aborted && !progress.signal.aborted) onStage(data.stage)
    } catch {
      // The POST is authoritative for errors.
    }
    if (!signal.aborted && !progress.signal.aborted) timer = setTimeout(check, 2000)
  }
  let timer = onStage && setTimeout(check, 900)
  try {
    const { data } = await api.post(url, payload, { signal, timeout, headers: { 'X-Generation-ID': id } })
    return data
  } finally {
    clearTimeout(timer)
    progress.abort()
  }
}
