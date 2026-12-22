import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { accountsApi } from '../api/resources'
import { createDraft } from '../api/drafts'
import VariantMediaEditor, { mediaPatchPayload } from '../components/posts/VariantMediaEditor'
import { useToast } from '../context/ToastContext'

const emptyMedia = {
  kind: 'none',
  url: '',
  title: '',
  file: null,
  preview: '',
  urlDraft: '',
  kindOverride: 'image',
  removed: false,
}

export default function ComposePostPage() {
  const toast = useToast()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { data: accounts = [] } = useQuery({ queryKey: ['accounts'], queryFn: accountsApi.list })
  const activeAccounts = accounts.filter((account) => account.is_active)
  const [body, setBody] = useState('')
  const [selected, setSelected] = useState([])
  const [media, setMedia] = useState(emptyMedia)

  const chosen = activeAccounts.filter((account) => selected.includes(account.id))
  const limit = useMemo(() => {
    const limits = chosen.map((account) => account.char_limit).filter(Boolean)
    return limits.length ? Math.min(...limits) : 0
  }, [chosen])
  const hasAsset = Boolean(media.file || (media.urlDraft || '').trim())
  const min = hasAsset ? 1 : 80
  const blocked =
    !body.trim() ||
    chosen.length === 0 ||
    body.length < min ||
    (limit && body.length > limit)

  const mutation = useMutation({
    mutationFn: createDraft,
    onSuccess: (bundle, variables) => {
      queryClient.invalidateQueries({ queryKey: ['drafts'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
      queryClient.invalidateQueries({ queryKey: ['publish-logs'] })
      toast.push(
        variables.publish
          ? `Post queued for ${chosen.length} account${chosen.length === 1 ? '' : 's'}.`
          : `Saved draft ${bundle.id}.`,
      )
      navigate(`/posts/${bundle.id}`)
    },
    onError: (err) => {
      const msg =
        err.data?.detail ||
        (Array.isArray(err.data?.errors) ? err.data.errors.join(' ') : null) ||
        err.message
      toast.push(msg, 'error')
    },
  })

  const submit = (publish) => {
    mutation.mutate({
      body: body.replace(/\r\n/g, '\n'),
      account_ids: chosen.map((account) => account.id),
      publish,
      ...mediaPatchPayload(media),
    })
  }

  return (
    <div className="stack">
      <div className="detail-head">
        <Link className="ghost" to="/posts">
          ← Back to posts
        </Link>
      </div>
      <form
        className="card stack"
        onSubmit={(event) => {
          event.preventDefault()
          submit(false)
        }}
      >
        <h2>New post</h2>
        <p className="help">Write a post, choose accounts, then save it as a draft or publish it now.</p>
        <label className="detail-field">
          Post text
          <textarea value={body} onChange={(e) => setBody(e.target.value)} />
        </label>
        <p className={`count ${limit && body.length > limit ? 'over' : ''}`}>
          {body.length}
          {limit ? ` / ${limit}` : ' chars'}
          {!hasAsset ? ` · min ${min}` : ''}
        </p>
        <div>
          <p className="meta">Accounts</p>
          {activeAccounts.length === 0 && <p className="empty">Add an active publisher account first.</p>}
          {activeAccounts.map((account) => (
            <label className="check" key={account.id}>
              <input
                type="checkbox"
                checked={selected.includes(account.id)}
                onChange={(e) =>
                  setSelected((prev) =>
                    e.target.checked ? [...prev, account.id] : prev.filter((id) => id !== account.id),
                  )
                }
              />
              {account.account_key} · {account.plugin_type} · {account.char_limit} characters
            </label>
          ))}
        </div>
        <VariantMediaEditor
          variant={{ asset_kind: 'none', asset_url: '', asset_title: '' }}
          draft={media}
          onChange={setMedia}
        />
        <div className="row">
          <button className="btn" type="submit" disabled={mutation.isPending || blocked}>
            Save draft
          </button>
          <button
            className="btn allow"
            type="button"
            disabled={mutation.isPending || blocked}
            onClick={() => submit(true)}
          >
            Post now
          </button>
        </div>
      </form>
    </div>
  )
}
