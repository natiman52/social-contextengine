import { useState } from 'react'
import FieldErrors from './FieldErrors'

const initial = {
  name: '',
  plugin_name: '',
  api_key: '',
  model: '',
  base_url: '',
  priority: 100,
  is_active: true,
}

export default function ProviderForm({ plugins = [], onSubmit }) {
  const [form, setForm] = useState(initial)
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)
  const set = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))
  const showGrokUrl = form.plugin_name === 'grok'

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setFieldErrors({})
    try {
      await onSubmit(form)
      setForm({ ...initial, plugin_name: plugins[0] || '' })
    } catch (err) {
      if (err.data && typeof err.data === 'object') {
        const mapped = {}
        Object.entries(err.data).forEach(([key, value]) => {
          if (Array.isArray(value)) mapped[key] = value
        })
        setFieldErrors(mapped)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <form className="panel stack" onSubmit={handleSubmit}>
      <h2>Add a provider</h2>
      <label>
        Name
        <input value={form.name} onChange={(e) => set('name', e.target.value)} required />
        <FieldErrors errors={fieldErrors.name} />
      </label>
      <label>
        Type
        <select value={form.plugin_name} onChange={(e) => set('plugin_name', e.target.value)} required>
          <option value="">Select…</option>
          {plugins.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <FieldErrors errors={fieldErrors.plugin_name} />
      </label>
      <label>
        API key
        <input
          value={form.api_key}
          onChange={(e) => set('api_key', e.target.value)}
          placeholder="env:VAR_NAME"
          autoComplete="off"
          required
        />
        <FieldErrors errors={fieldErrors.api_key} />
      </label>
      <label>
        Model
        <input value={form.model} onChange={(e) => set('model', e.target.value)} placeholder="optional" />
        <FieldErrors errors={fieldErrors.model} />
      </label>
      {showGrokUrl && (
        <label>
          Base URL
          <input
            value={form.base_url}
            onChange={(e) => set('base_url', e.target.value)}
            placeholder="https://api.x.ai/v1"
          />
          <FieldErrors errors={fieldErrors.base_url} />
        </label>
      )}
      <label>
        Priority
        <input type="number" min={0} value={form.priority} onChange={(e) => set('priority', Number(e.target.value))} />
        <span className="help">Lower numbers are tried first.</span>
        <FieldErrors errors={fieldErrors.priority} />
      </label>
      <label className="check">
        <input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} /> Active
      </label>
      <button className="btn" type="submit" disabled={submitting}>
        Add provider
      </button>
    </form>
  )
}