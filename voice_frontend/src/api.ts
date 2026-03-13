const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

export type Agent = {
  id: string
  name: string
  system_prompt: string
  voice: string
  created_at: string
  is_default: boolean
}

export type Voice = {
  id: string
  shorthand: string
  label: string
}

export async function fetchAgents(): Promise<Agent[]> {
  const res = await fetch(`${API_BASE}/api/agents`)
  return res.json()
}

export async function fetchVoices(): Promise<Voice[]> {
  const res = await fetch(`${API_BASE}/api/voices`)
  return res.json()
}

export async function createAgent(data: {
  name: string; system_prompt: string; voice: string
}): Promise<Agent> {
  const res = await fetch(`${API_BASE}/api/agents`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  return res.json()
}

export async function deleteAgent(id: string): Promise<void> {
  await fetch(`${API_BASE}/api/agents/${id}`, { method: 'DELETE' })
}
