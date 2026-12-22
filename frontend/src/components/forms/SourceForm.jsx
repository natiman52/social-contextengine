import { useEffect, useState } from 'react'
import FieldErrors from './FieldErrors'

const initial = {
  name: '',
  plugin_name: '',
  feed_url: '',
  channels: '',
  users: '',
  tags: '',
  bearer_token: '',
  page_limit: 1,
  config_json: '',
  interval: 300,
  is_active: true,
}

function formFromSource(source) {
  if (!source) return initial
  return {
    ...initial,
    name: source.name || '',
    plugin_name: source.plugin_name || '',
    feed_url: source.feed_url || '',
    channels: source.channels || '',
    users: source.users || '',
    tags: source.tags || '',
    bearer_token: '',
    config_json:
      source.plugin_name && !['rss', 'telegram', 'x'].includes(source.plugin_name)
        ? JSON.stringify(source.config_json || {}, null, 2)
        : '',
    interval: source.interval || 300,
    is_active: source.is_active !== false,
  }
}

export default function SourceForm({ plugins = [], onSubmit, source = null, onCancel }) {
  const [form, setForm] = useState(() => formFromSource(source))
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)
  const editing = Boolean(source)

  useEffect(() => {
    setForm(formFromSource(source))
    setFieldErrors({})
  }, [source])

  const plugin = form.plugin_name
  const showRss = plugin === 'rss'
  const showTelegram = plugin === 'telegram'
  const showX = plugin === 'x'
  const showOther = plugin && !showRss && !showTelegram && !showX

  const set = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setFieldErrors({})
    try {
      await onSubmit(form)
      if (!editing) setForm({ ...initial, plugin_name: plugins[0] || '' })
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
      <h2>{editing ? `Edit ${source.name}` : 'Add a source'}</h2>
      <FieldErrors errors={fieldErrors.non_field_errors} />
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
      {showRss && (
        <label>
          Feed URL
          <input
            value={form.feed_url}
            onChange={(e) => set('feed_url', e.target.value)}
            placeholder="https://example.com/feed.xml"
          />
          <FieldErrors errors={fieldErrors.feed_url} />
        </label>
      )}
      {showTelegram && (
        <>
          <label>
            Channels
            <input
              value={form.channels}
              onChange={(e) => set('channels', e.target.value)}
              placeholder="@channel or https://t.me/channel, separated by commas"
            />
            <FieldErrors errors={fieldErrors.channels} />
          </label>
          <p className="help">Each poll keeps the 10 most recent public posts.</p>
        </>
      )}
      {showX && (
        <>
          <label>
            Users
            <input
              value={form.users}
              onChange={(e) => set('users', e.target.value)}
              placeholder="@user or https://x.com/user, separated by commas"
            />
            <FieldErrors errors={fieldErrors.users} />
          </label>
          <label>
            Tags
            <input
              value={form.tags}
              onChange={(e) => set('tags', e.target.value)}
              placeholder="news, ai, ethiopia"
            />
            <span className="help">Add users, tags, or both. Each poll keeps recent matching posts.</span>
            <FieldErrors errors={fieldErrors.tags} />
          </label>
          <label>
            Bearer token
            <input
              value={form.bearer_token}
              onChange={(e) => set('bearer_token', e.target.value)}
              placeholder={editing ? 'Leave empty to keep the current token' : 'env:X_BEARER_TOKEN'}
              autoComplete="off"
            />
            <FieldErrors errors={fieldErrors.bearer_token} />
          </label>
        </>
      )}
      {showOther && (
        <label>
          Config JSON
          <textarea
            rows={4}
            value={form.config_json}
            onChange={(e) => set('config_json', e.target.value)}
            placeholder='{"feed_url": "https://..."}'
          />
          <FieldErrors errors={fieldErrors.config_json} />
        </label>
      )}
      <label>
        Interval
        <input
          type="number"
          min={1}
          value={form.interval}
          onChange={(e) => set('interval', Number(e.target.value))}
        />
        <span className="help">Seconds between pulls.</span>
        <FieldErrors errors={fieldErrors.interval} />
      </label>
      <label className="check">
        <input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} /> Active
      </label>
      <div className="row">
        <button className="btn" type="submit" disabled={submitting}>
          {editing ? 'Save source' : 'Add source'}
        </button>
        {editing && (
          <button className="ghost" type="button" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  )
}