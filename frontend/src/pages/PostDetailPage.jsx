import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import {
  approveDraft,
  approveVariant,
  fetchDraft,
  patchVariant,
  rejectDraft,
  rejectVariant,
} from '../api/drafts'
import VariantMediaEditor, {
  mediaDraftFromVariant,
  mediaHasAsset,
  mediaPatchPayload,
} from '../components/posts/VariantMediaEditor'
import { useToast } from '../context/ToastContext'
import { timeAgo } from '../utils/format'

function uniqueStatuses(variants = []) {
  const seen = new Map()
  variants.forEach((variant) => {
    if (!seen.has(variant.status)) {
      seen.set(variant.status, variant.status_label || variant.status)
    }
  })
  return [...seen.entries()]
}

function variantBlocked(variant, bodies, media) {
  const body = (bodies[variant.id] ?? '').replace(/\r\n/g, '\n')
  const max = variant.char_limit
  const hasAsset = mediaHasAsset(media[variant.id], variant)
  const min = hasAsset ? 1 : variant.min_chars || 1
  return !body.trim() || body.length < min || (max && body.length > max)
}

export default function PostDetailPage() {
  const { id } = useParams()
  const toast = useToast()
  const queryClient = useQueryClient()
  const [bodies, setBodies] = useState({})
  const [media, setMedia] = useState({})
  const [busy, setBusy] = useState(false)

  const {
    data: bundle,
    isLoading,
    error,
  } = useQuery({
    queryKey: ['draft', id],
    queryFn: () => fetchDraft(id),
    enabled: Boolean(id),
  })

  useEffect(() => {
    if (!bundle) return
    setBodies(Object.fromEntries((bundle.variants || []).map((v) => [v.id, v.body])))
    setMedia(Object.fromEntries((bundle.variants || []).map((v) => [v.id, mediaDraftFromVariant(v)])))
  }, [bundle])

  const variants = bundle?.variants || []
  const pendingVariants = variants.filter((variant) => variant.status === 'PENDING')
  const statuses = uniqueStatuses(variants)

  const allowBlocked = pendingVariants.some((variant) => variantBlocked(variant, bodies, media))

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['draft', id] })
    queryClient.invalidateQueries({ queryKey: ['drafts'] })
    queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    queryClient.invalidateQueries({ queryKey: ['publish-logs'] })
  }

  const saveVariant = async (variant) => {
    const body = (bodies[variant.id] ?? '').replace(/\r\n/g, '\n')
    return patchVariant(bundle.id, variant.id, {
      body,
      ...mediaPatchPayload(media[variant.id]),
    })
  }

  const savePending = async () => {
    await Promise.all(pendingVariants.map((variant) => saveVariant(variant)))
  }

  const onSave = async () => {
    setBusy(true)
    try {
      await savePending()
      toast.push(`Saved bundle ${bundle.id}.`)
      invalidateAll()
    } catch (err) {
      const msg =
        err.data?.detail ||
        (Array.isArray(err.data) ? err.data.join(' ') : null) ||
        err.message
      toast.push(msg, 'error')
    } finally {
      setBusy(false)
    }
  }

  const onApprove = async () => {
    setBusy(true)
    try {
      await savePending()
      await approveDraft(bundle.id)
      toast.push(`Allowed remaining drafts on bundle ${bundle.id}. Publishing is queued.`)
      invalidateAll()
    } catch (err) {
      const msg =
        err.data?.detail ||
        (Array.isArray(err.data?.errors) ? err.data.errors.join(' ') : null) ||
        err.message
      toast.push(msg, 'error')
    } finally {
      setBusy(false)
    }
  }

  const onReject = async () => {
    setBusy(true)
    try {
      await rejectDraft(bundle.id)
      toast.push(`Rejected remaining drafts on bundle ${bundle.id}.`)
      invalidateAll()
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const onApproveVariant = async (variant) => {
    setBusy(true)
    try {
      await saveVariant(variant)
      await approveVariant(bundle.id, variant.id)
      toast.push(`Allowed ${variant.publisher_account_key}. Publishing is queued.`)
      invalidateAll()
    } catch (err) {
      const msg =
        err.data?.detail ||
        (Array.isArray(err.data?.errors) ? err.data.errors.join(' ') : null) ||
        err.message
      toast.push(msg, 'error')
    } finally {
      setBusy(false)
    }
  }

  const onRejectVariant = async (variant) => {
    setBusy(true)
    try {
      await rejectVariant(bundle.id, variant.id)
      toast.push(`Rejected ${variant.publisher_account_key}.`)
      invalidateAll()
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  const onRemoveAsset = async (variant) => {
    setBusy(true)
    try {
      await patchVariant(bundle.id, variant.id, { clear_asset: true })
      toast.push(`Removed asset from ${variant.publisher_account_key}.`)
      invalidateAll()
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="stack">
      <div className="detail-head">
        <Link className="ghost" to="/posts">
          ← Back to posts
        </Link>
      </div>

      {isLoading && <p className="meta">Loading post…</p>}

      {!isLoading && error && (
        <div className="card">
          <h2>{error.status === 404 ? 'Post not found' : 'Could not load post'}</h2>
          <p className="meta">
            {error.status === 404
              ? `Bundle ${id} does not exist.`
              : error.data?.detail || error.message}
          </p>
        </div>
      )}

      {!isLoading && bundle && (
        <>
          <div className="card">
            <div className="post-head">
              <div>
                <div className="row">
                  {statuses.length > 0 ? (
                    statuses.map(([code, label]) => (
                      <span key={code} className={`pill ${code}`}>
                        {label}
                      </span>
                    ))
                  ) : (
                    <span className="pill">No variants</span>
                  )}
                  <h1 className="detail-title">Bundle {bundle.id}</h1>
                </div>
                <p className="meta">
                  {bundle.source_name && <>{bundle.source_name} · </>}
                  {variants.length} {variants.length === 1 ? 'variant' : 'variants'} · Created{' '}
                  {timeAgo(bundle.created_at)}
                  {bundle.updated_at && <> · Updated {timeAgo(bundle.updated_at)}</>}
                </p>
              </div>
              {pendingVariants.length > 0 && (
                <div className="row">
                  <button
                    className="btn allow"
                    type="button"
                    disabled={busy || allowBlocked}
                    onClick={onApprove}
                  >
                    Allow remaining
                  </button>
                  <button className="ghost" type="button" disabled={busy} onClick={onSave}>
                    Save
                  </button>
                  <button className="btn stop" type="button" disabled={busy} onClick={onReject}>
                    Reject remaining
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="detail-grid">
            <div className="stack">
              {variants.length === 0 && (
                <div className="card">
                  <p className="empty">This bundle has no draft variants.</p>
                </div>
              )}
              {variants.map((variant) => {
                const isPending = variant.status === 'PENDING'
                const text = isPending ? (bodies[variant.id] ?? '') : variant.body
                const limit = variant.char_limit
                const hasAsset = isPending
                  ? mediaHasAsset(media[variant.id], variant)
                  : Boolean(variant.asset_kind && variant.asset_kind !== 'none' && variant.asset_url)
                const min = hasAsset ? 1 : variant.min_chars || 1
                const size = text.length
                const over = limit && size > limit
                const under = isPending && size < min
                const blocked = isPending && variantBlocked(variant, bodies, media)
                return (
                  <article className="card" key={variant.id}>
                    <div className="post-head">
                      <div>
                        <h3>{variant.publisher_account_key}</h3>
                        <p className="meta">
                          {variant.plugin_type} · {variant.format_profile}
                        </p>
                      </div>
                      <span className={`pill ${variant.status}`}>{variant.status_label}</span>
                    </div>

                    {isPending ? (
                      <label className="detail-field">
                        Post text
                        <textarea
                          value={text}
                          onChange={(e) =>
                            setBodies((prev) => ({ ...prev, [variant.id]: e.target.value }))
                          }
                        />
                      </label>
                    ) : (
                      <pre className="variant-body">{text}</pre>
                    )}

                    <p className={`count ${over || under ? 'over' : ''}`}>
                      {size}
                      {limit ? ` / ${limit}` : ' chars'}
                      {isPending && min > 1 ? ` · min ${min}` : ''}
                    </p>

                    <VariantMediaEditor
                      variant={variant}
                      draft={media[variant.id]}
                      readOnly={!isPending}
                      busy={busy}
                      onChange={(next) =>
                        setMedia((prev) => ({
                          ...prev,
                          [variant.id]: next,
                        }))
                      }
                      onRemove={() => onRemoveAsset(variant)}
                    />

                    {isPending && (
                      <div className="row actions">
                        <button
                          className="btn allow"
                          type="button"
                          disabled={busy || blocked}
                          onClick={() => onApproveVariant(variant)}
                        >
                          Allow this draft
                        </button>
                        <button
                          className="btn stop"
                          type="button"
                          disabled={busy}
                          onClick={() => onRejectVariant(variant)}
                        >
                          Reject this draft
                        </button>
                      </div>
                    )}
                  </article>
                )
              })}
            </div>

            <aside className="panel">
              <h2>Source items</h2>
              {(!bundle.preview_items || bundle.preview_items.length === 0) && (
                <p className="empty">No source items attached.</p>
              )}
              {bundle.preview_items?.length > 0 && (
                <div className="stack">
                  {bundle.preview_items.map((item) => {
                    const isSelected = bundle.selected_item_id === item.id
                    return (
                      <div className="item" key={item.id}>
                        <div className="row">
                          {isSelected && <span className="pill on">Selected</span>}
                          {item.source_url ? (
                            <a href={item.source_url} target="_blank" rel="noreferrer">
                              {item.title || item.external_id}
                            </a>
                          ) : (
                            <span>{item.title || item.external_id}</span>
                          )}
                        </div>
                        {item.source_name && <p className="meta">{item.source_name}</p>}
                      </div>
                    )
                  })}
                </div>
              )}
            </aside>
          </div>
        </>
      )}
    </div>
  )
}
