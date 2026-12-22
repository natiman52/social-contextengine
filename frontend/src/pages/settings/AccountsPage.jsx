import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchPlugins } from '../../api/dashboard'
import {
  accountsApi,
  confirmTelegramLogin,
  connectXAccount,
  startTelegramLogin,
} from '../../api/resources'
import AccountForm from '../../components/forms/AccountForm'
import { useToast } from '../../context/ToastContext'

function TelegramLoginForm({ account, onDone }) {
  const toast = useToast()
  const [phone, setPhone] = useState('')
  const [apiId, setApiId] = useState('')
  const [apiHash, setApiHash] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [attemptId, setAttemptId] = useState(null)
  const [needsPassword, setNeedsPassword] = useState(false)
  const [busy, setBusy] = useState(false)

  const sendCode = async (event) => {
    event.preventDefault()
    setBusy(true)
    try {
      const result = await startTelegramLogin(account.id, {
        phone,
        api_id: apiId,
        api_hash: apiHash,
      })
      setAttemptId(result.attempt_id)
      toast.push(`Telegram sent a login code for ${account.account_key}.`)
    } catch (err) {
      toast.push(err.data?.detail || err.message || 'Could not send the Telegram code.', 'error')
    } finally {
      setBusy(false)
    }
  }

  const confirm = async (event) => {
    event.preventDefault()
    setBusy(true)
    try {
      const result = await confirmTelegramLogin(account.id, {
        attempt_id: attemptId,
        code,
        password,
      })
      if (result.needs_password) {
        setNeedsPassword(true)
        toast.push('This Telegram account needs the 2FA password.')
        return
      }
      toast.push(`Telegram userbot connected for ${account.account_key}.`)
      onDone()
    } catch (err) {
      toast.push(err.data?.detail || err.message || 'Telegram login failed.', 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="stack" onSubmit={attemptId ? confirm : sendCode}>
      {!attemptId && (
        <>
          <label>
            Phone
            <input value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+251..." required />
          </label>
          <label>
            API id
            <input
              value={apiId}
              onChange={(e) => setApiId(e.target.value)}
              placeholder="Leave empty to use TG_API_ID"
            />
          </label>
          <label>
            API hash
            <input
              value={apiHash}
              onChange={(e) => setApiHash(e.target.value)}
              placeholder="Leave empty to use TG_API_HASH"
              autoComplete="off"
            />
          </label>
          <button className="btn" type="submit" disabled={busy}>
            Send login code
          </button>
        </>
      )}
      {attemptId && (
        <>
          <label>
            Login code
            <input value={code} onChange={(e) => setCode(e.target.value)} required={!needsPassword} />
          </label>
          {needsPassword && (
            <label>
              2FA password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="off"
                required
              />
            </label>
          )}
          <button className="btn" type="submit" disabled={busy}>
            Confirm login
          </button>
        </>
      )}
    </form>
  )
}

export default function AccountsPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { data: pluginsMeta } = useQuery({ queryKey: ['meta', 'plugins'], queryFn: fetchPlugins })
  const { data: accounts = [] } = useQuery({ queryKey: ['accounts'], queryFn: accountsApi.list })
  const [telegramLoginId, setTelegramLoginId] = useState(null)
  const [editing, setEditing] = useState(null)

  const startXConnect = async (account) => {
    const result = await connectXAccount(account.id)
    window.open(result.authorize_url, '_blank', 'noopener,noreferrer')
    toast.push(`Approve X access for ${account.account_key}, then refresh this page.`)
  }

  const createMutation = useMutation({
    mutationFn: accountsApi.create,
    onSuccess: async (account) => {
      toast.push(`Added account ${account.account_key}.`)
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
      if (account.plugin_type === 'x') {
        try {
          await startXConnect(account)
        } catch (err) {
          toast.push(err.message || 'X account saved. Connect it from the list.', 'error')
        }
      }
      if (account.plugin_type === 'telegram') {
        setTelegramLoginId(account.id)
      }
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, body }) => accountsApi.patch(id, body),
    onSuccess: (account) => {
      toast.push(`Saved account ${account.account_key}.`)
      setEditing(null)
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    },
  })

  const patchMutation = useMutation({
    mutationFn: ({ id, patch }) => accountsApi.patch(id, patch),
    onSuccess: (account, { patch }) => {
      if ('is_active' in patch) {
        toast.push(`${account.account_key} is ${account.is_active ? 'on' : 'paused'}.`)
      } else if ('auto_publish' in patch) {
        toast.push(`Auto-publish for ${account.account_key} is ${account.auto_publish ? 'on' : 'off'}.`)
      }
      queryClient.invalidateQueries({ queryKey: ['accounts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    },
  })

  return (
    <>
      <h2>Accounts</h2>
      <div className="split">
        <AccountForm
          plugins={pluginsMeta?.publisher || []}
          account={editing}
          onCancel={() => setEditing(null)}
          onSubmit={(body) =>
            editing ? updateMutation.mutateAsync({ id: editing.id, body }) : createMutation.mutateAsync(body)
          }
        />
        <div className="panel">
          {accounts.length === 0 && <p className="empty">No accounts yet.</p>}
          {accounts.map((account) => (
            <div className="item" key={account.id}>
              <div className="row">
                <h3>{account.account_key}</h3>
                <span className={`pill ${account.is_active ? 'on' : 'off'}`}>
                  {account.is_active ? 'On' : 'Paused'}
                </span>
              </div>
              <p className="meta">
                {account.plugin_type} · {account.format_profile} · {account.char_limit} characters · auto-publish{' '}
                {account.auto_publish ? 'on' : 'off'}
                {account.plugin_type === 'x' && (
                  <> · {account.x_connected ? 'X connected' : 'X not connected'}</>
                )}
                {account.plugin_type === 'telegram' && (
                  <> · {account.telegram_userbot_connected ? 'userbot connected' : 'userbot not connected'}</>
                )}
              </p>
              <div className="row">
                <button type="button" className="ghost" onClick={() => setEditing(account)}>
                  Edit
                </button>
                {account.plugin_type === 'x' && (
                  <button
                    type="button"
                    className="ghost"
                    onClick={async () => {
                      try {
                        await startXConnect(account)
                      } catch (err) {
                        toast.push(err.message || 'Could not start X login.', 'error')
                      }
                    }}
                  >
                    {account.x_connected ? 'Reconnect X' : 'Connect X'}
                  </button>
                )}
                {account.plugin_type === 'telegram' && (
                  <button
                    type="button"
                    className="ghost"
                    onClick={() =>
                      setTelegramLoginId((current) => (current === account.id ? null : account.id))
                    }
                  >
                    {account.telegram_userbot_connected ? 'Reconnect Telegram' : 'Connect Telegram'}
                  </button>
                )}
                <button
                  type="button"
                  className="ghost"
                  onClick={() =>
                    patchMutation.mutate({ id: account.id, patch: { is_active: !account.is_active } })
                  }
                >
                  {account.is_active ? 'Pause' : 'Turn on'}
                </button>
                <button
                  type="button"
                  className="ghost"
                  onClick={() =>
                    patchMutation.mutate({
                      id: account.id,
                      patch: { auto_publish: !account.auto_publish },
                    })
                  }
                >
                  {account.auto_publish ? 'Turn auto-publish off' : 'Turn auto-publish on'}
                </button>
              </div>
              {telegramLoginId === account.id && (
                <TelegramLoginForm
                  account={account}
                  onDone={() => {
                    setTelegramLoginId(null)
                    queryClient.invalidateQueries({ queryKey: ['accounts'] })
                  }}
                />
              )}
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
