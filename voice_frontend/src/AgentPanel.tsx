import React, { useEffect, useState } from 'react'
import { Agent, Voice, fetchAgents, fetchVoices, createAgent, deleteAgent } from './api'

type Props = {
  onSelect: (agentId: string, agentName: string) => void
}

export default function AgentPanel({ onSelect }: Props) {
  const [agents, setAgents] = useState<Agent[]>([])
  const [voices, setVoices] = useState<Voice[]>([])
  const [loading, setLoading] = useState(true)

  // form state
  const [name, setName] = useState('')
  const [prompt, setPrompt] = useState('')
  const [voice, setVoice] = useState('hi-IN-SwaraNeural')
  const [creating, setCreating] = useState(false)

  async function load() {
    try {
      const [a, v] = await Promise.all([fetchAgents(), fetchVoices()])
      setAgents(a)
      setVoices(v)
    } catch (e) {
      console.error('Failed to load agents:', e)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault()
    if (!name.trim() || !prompt.trim()) return
    setCreating(true)
    try {
      const agent = await createAgent({ name: name.trim(), system_prompt: prompt.trim(), voice })
      setAgents(prev => [...prev, agent])
      setName('')
      setPrompt('')
      setVoice('hi-IN-SwaraNeural')
    } catch (err) {
      console.error('Failed to create agent:', err)
    } finally {
      setCreating(false)
    }
  }

  async function handleDelete(id: string) {
    try {
      await deleteAgent(id)
      setAgents(prev => prev.filter(a => a.id !== id))
    } catch (err) {
      console.error('Failed to delete agent:', err)
    }
  }

  function voiceLabel(voiceId: string): string {
    const v = voices.find(v => v.id === voiceId || v.shorthand === voiceId)
    return v ? v.label : voiceId
  }

  if (loading) {
    return <div className="agent-panel"><p className="caption">Loading agents...</p></div>
  }

  return (
    <div className="agent-panel">
      <h2 className="agent-section-title">Your Agents</h2>
      <div className="agent-grid">
        {agents.map(a => (
          <div className="agent-card" key={a.id}>
            <div className="agent-card-header">
              <strong className="agent-card-name">{a.name}</strong>
              {a.is_default && <span className="agent-badge-default">Default</span>}
            </div>
            <div className="agent-card-voice caption">{voiceLabel(a.voice)}</div>
            <div className="agent-card-prompt caption">{a.system_prompt.slice(0, 120)}...</div>
            <div className="agent-card-actions">
              <button className="btn btn-primary" onClick={() => onSelect(a.id, a.name)}>
                Use Agent
              </button>
              {!a.is_default && (
                <button className="btn btn-danger" onClick={() => handleDelete(a.id)}>
                  Delete
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      <h2 className="agent-section-title" style={{ marginTop: 32 }}>Create New Agent</h2>
      <form className="agent-form" onSubmit={handleCreate}>
        <input
          className="agent-input"
          type="text"
          placeholder="Agent Name (e.g., Doctor Raj)"
          value={name}
          onChange={e => setName(e.target.value)}
          required
        />
        <textarea
          className="agent-textarea"
          placeholder="System Prompt — describe the agent's persona, language, behavior..."
          value={prompt}
          onChange={e => setPrompt(e.target.value)}
          rows={5}
          required
        />
        <select
          className="agent-select"
          value={voice}
          onChange={e => setVoice(e.target.value)}
        >
          {voices.map(v => (
            <option key={v.id} value={v.id}>{v.label}</option>
          ))}
        </select>
        <button className="btn btn-primary" type="submit" disabled={creating}>
          {creating ? 'Creating...' : 'Create Agent'}
        </button>
      </form>
    </div>
  )
}
