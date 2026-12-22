import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { rejectDraft } from '../../api/drafts'
import { useToast } from '../../context/ToastContext'
import { timeAgo } from '../../utils/format'

function previewText(bundle) {
  const firstBody = (bundle.variants || []).find((variant) => variant.body?.trim())?.body?.trim()
  if (firstBody) {
    return firstBody.length > 160 ? `${firstBody.slice(0, 160).trimEnd()}…` : firstBody
  }
  const firstItem = bundle.preview_items?.[0]
  return firstItem?.title || firstItem?.external_id || ''
}

export default function PendingBundleCard({ bundle }) {
  const toast = useToast()
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState(false)
  const variants = bundle.variants || []
  const excerpt = previewText(bundle)

  const onReject = async () => {
    setBusy(true)
    try {
      await rejectDraft(bundle.id)
      toast.push(`Rejected bundle ${bundle.id}.`)
      queryClient.invalidateQueries({ queryKey: ['drafts'] })
      queryClient.invalidateQueries({ queryKey: ['draft', String(bundle.id)] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="card">
      <div className="post-head">
        <div>
          <span className="pill">Pending</span>{' '}
          <Link className="bundle-link" to={`/posts/${bundle.id}`}>
            <strong>Bundle {bundle.id}</strong>
          </Link>
          <span className="meta">
            {bundle.source_name && <> · {bundle.source_name}</>}
            {' · '}
            {timeAgo(bundle.created_at)}
          </span>
        </div>
        <span className="meta">
          {variants.length} {variants.length === 1 ? 'variant' : 'variants'}
        </span>
      </div>

      {excerpt ? (
        <p className="excerpt">{excerpt}</p>
      ) : (
        <p className="empty">This bundle has no draft text.</p>
      )}

      {variants.length > 0 && (
        <div className="row variant-chips">
          {variants.map((variant) => (
            <span className="variant-chip" key={variant.id}>
              <strong>{variant.publisher_account_key}</strong>
              <span className="meta"> · {variant.plugin_type}</span>
              {variant.asset_kind && variant.asset_kind !== 'none' && (
                <span className="meta"> · {variant.asset_kind}</span>
              )}
            </span>
          ))}
        </div>
      )}

      <div className="row actions">
        <Link className="btn" to={`/posts/${bundle.id}`}>
          View variants
        </Link>
        <button className="btn stop" type="button" disabled={busy} onClick={onReject}>
          Reject
        </button>
      </div>
    </article>
  )
}
