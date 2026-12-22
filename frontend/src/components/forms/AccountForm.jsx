import { useEffect, useState } from 'react'
import FieldErrors from './FieldErrors'

const DEFAULTS = {
  telegram: { format_profile: 'short_post', char_limit: 4096 },
  x: { format_profile: 'short_post', char_limit: 280 },
  linkedin: { format_profile: 'linkedin_post', char_limit: 3000 },
}

const initial = {
  account_key: '',
  plugin_type: '',
  format_profile: '',
  char_limit: 280,
  auto_publish: false,
  is_active: true,
  bot_token: '',
  chat_id: '',
  api_id: '',
  api_hash: '',
  session_string: '',
  phone: '',
  access_token: '',
  redirect_uri: '',
  li_access_token: '',
  author_urn: '',
  refresh_token: '',
  expires_at: '',
  client_id: '',
  client_secret: '',
}

function formFromAccount(account) {
  if (!account) return initial
  return {
    ...initial,
    account_key: account.account_key || '',
    plugin_type: account.plugin_type || '',
    format_profile: account.format_profile || '',
    char_limit: account.char_limit || 280,
    auto_publish: Boolean(account.auto_publish),
    is_active: account.is_active !== false,
    chat_id: account.chat_id || '',
    client_id: account.client_id || '',
    redirect_uri: account.redirect_uri || '',
    author_urn: account.author_urn || '',
  }
}

export default function AccountForm({ plugins = [], onSubmit, account = null, onCancel }) {
  const [form, setForm] = useState(() => formFromAccount(account))
  const [fieldErrors, setFieldErrors] = useState({})
  const [submitting, setSubmitting] = useState(false)
  const [stockProfile, setStockProfile] = useState(!account)
  const [stockLimit, setStockLimit] = useState(!account)
  const editing = Boolean(account)

  const plugin = form.plugin_type
  const set = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))

  useEffect(() => {
    setForm(formFromAccount(account))
    setFieldErrors({})
    setStockProfile(!account)
    setStockLimit(!account)
  }, [account])

  useEffect(() => {
    if (!plugin || !DEFAULTS[plugin]) return
    if (stockProfile) set('format_profile', DEFAULTS[plugin].format_profile)
    if (stockLimit) set('char_limit', DEFAULTS[plugin].char_limit)
  }, [plugin, stockProfile, stockLimit])

  const onPluginChange = (value) => {
    set('plugin_type', value)
    setStockProfile(true)
    setStockLimit(true)
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setFieldErrors({})
    try {
      await onSubmit(form)
      if (!editing) setForm({ ...initial, plugin_type: plugins[0] || '' })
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
      <h2>{editing ? `Edit ${account.account_key}` : 'Add an account'}</h2>
      <p className="help">
        Secrets can be <code>env:VAR_NAME</code>. They are stored encrypted and read when posting.
        {editing ? ' Leave secret fields empty to keep the current values.' : ''}
      </p>
      <label>
        Account key
        <input value={form.account_key} onChange={(e) => set('account_key', e.target.value)} placeholder="tg_main" required />
        <FieldErrors errors={fieldErrors.account_key} />
      </label>
      <label>
        Network
        <select value={form.plugin_type} onChange={(e) => onPluginChange(e.target.value)} required>
          <option value="">Select…</option>
          {plugins.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <FieldErrors errors={fieldErrors.plugin_type} />
      </label>
      <label>
        Format
        <input
          value={form.format_profile}
          onChange={(e) => {
            setStockProfile(false)
            set('format_profile', e.target.value)
          }}
          placeholder="short_post"
        />
        <span className="help">Schema field, such as short_post or linkedin_post.</span>
        <FieldErrors errors={fieldErrors.format_profile} />
      </label>
      <label>
        Character limit
        <input
          type="number"
          min={1}
          value={form.char_limit}
          onChange={(e) => {
            setStockLimit(false)
            set('char_limit', Number(e.target.value))
          }}
        />
        <FieldErrors errors={fieldErrors.char_limit} />
      </label>
      {plugin === 'telegram' && (
        <>
          <p className="help">
            Forwarding and normal posting use a Telegram userbot. Create an app at my.telegram.org,
            save the account, then use Connect Telegram on this page.
          </p>
          <label>
            Channel
            <input value={form.chat_id} onChange={(e) => set('chat_id', e.target.value)} placeholder="@your_channel" />
            <FieldErrors errors={fieldErrors.chat_id} />
          </label>
          <label>
            API id
            <input value={form.api_id} onChange={(e) => set('api_id', e.target.value)} placeholder="env:TG_API_ID" />
            <FieldErrors errors={fieldErrors.api_id} />
          </label>
          <label>
            API hash
            <input value={form.api_hash} onChange={(e) => set('api_hash', e.target.value)} autoComplete="off" />
            <FieldErrors errors={fieldErrors.api_hash} />
          </label>
          <label>
            Phone
            <input value={form.phone} onChange={(e) => set('phone', e.target.value)} placeholder="+251..." />
            <FieldErrors errors={fieldErrors.phone} />
          </label>
          <label>
            Session string
            <input
              value={form.session_string}
              onChange={(e) => set('session_string', e.target.value)}
              autoComplete="off"
            />
            <span className="help">Leave empty and use Connect Telegram after saving.</span>
            <FieldErrors errors={fieldErrors.session_string} />
          </label>
          <label>
            Bot token
            <input value={form.bot_token} onChange={(e) => set('bot_token', e.target.value)} autoComplete="off" />
            <span className="help">Optional fallback for text posts. Forwarding still needs the userbot.</span>
            <FieldErrors errors={fieldErrors.bot_token} />
          </label>
        </>
      )}
      {plugin === 'x' && (
        <>
          <p className="help">
            Create an X app with OAuth 2.0, then connect this account after saving. Use PKCE; the
            callback URL must match the X app settings.
          </p>
          <label>
            Client id
            <input value={form.client_id} onChange={(e) => set('client_id', e.target.value)} autoComplete="off" />
            <FieldErrors errors={fieldErrors.client_id} />
          </label>
          <label>
            Client secret
            <input
              value={form.client_secret}
              onChange={(e) => set('client_secret', e.target.value)}
              autoComplete="off"
            />
            <span className="help">Needed for a confidential client. Use env:VAR_NAME if you prefer.</span>
            <FieldErrors errors={fieldErrors.client_secret} />
          </label>
          <label>
            Callback URL
            <input
              value={form.redirect_uri}
              onChange={(e) => set('redirect_uri', e.target.value)}
              placeholder="http://localhost:8005/oauth/x/callback/"
            />
            <FieldErrors errors={fieldErrors.redirect_uri} />
          </label>
        </>
      )}
      {plugin === 'linkedin' && (
        <>
          <label>
            Access token
            <input value={form.li_access_token} onChange={(e) => set('li_access_token', e.target.value)} autoComplete="off" />
            <FieldErrors errors={fieldErrors.li_access_token} />
          </label>
          <label>
            Author URN
            <input value={form.author_urn} onChange={(e) => set('author_urn', e.target.value)} placeholder="urn:li:person:..." />
            <FieldErrors errors={fieldErrors.author_urn} />
          </label>
          {['refresh_token', 'expires_at', 'client_id', 'client_secret'].map((field) => (
            <label key={field}>
              {field.replace(/_/g, ' ')}
              <input value={form[field]} onChange={(e) => set(field, e.target.value)} autoComplete="off" />
              <FieldErrors errors={fieldErrors[field]} />
            </label>
          ))}
        </>
      )}
      <label className="check">
        <input type="checkbox" checked={form.auto_publish} onChange={(e) => set('auto_publish', e.target.checked)} />{' '}
        Auto-publish without waiting
      </label>
      <label className="check">
        <input type="checkbox" checked={form.is_active} onChange={(e) => set('is_active', e.target.checked)} /> Active
      </label>
      <div className="row">
        <button className="btn" type="submit" disabled={submitting}>
          {editing ? 'Save account' : 'Add account'}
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