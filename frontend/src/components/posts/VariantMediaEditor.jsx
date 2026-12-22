import { useEffect, useMemo } from 'react'

const IMAGE_EXT = /\.(png|jpe?g|gif|webp)(\?|$)/i
const VIDEO_EXT = /\.(mp4|webm|mov|m4v)(\?|$)/i
const VIDEO_HOST = /(youtube\.com|youtu\.be|vimeo\.com|dailymotion\.com)/i

export function inferMediaKind(url, file) {
  if (file) {
    if ((file.type || '').startsWith('video/')) return 'video'
    if ((file.type || '').startsWith('image/')) return 'image'
    if (VIDEO_EXT.test(file.name || '')) return 'video'
    if (IMAGE_EXT.test(file.name || '')) return 'image'
  }
  const value = (url || '').trim()
  if (!value) return ''
  if (VIDEO_EXT.test(value) || VIDEO_HOST.test(value) || /\/(mp4|webm|mov|m4v)(\?|$)/i.test(value)) {
    return 'video'
  }
  if (IMAGE_EXT.test(value) || /\/(png|jpe?g|gif|webp)(\?|$)/i.test(value)) return 'image'
  return ''
}

export function mediaDraftFromVariant(variant) {
  return {
    kind: variant.asset_kind || 'none',
    url: variant.asset_url || '',
    title: variant.asset_title || '',
    file: null,
    preview: '',
    urlDraft: '',
    kindOverride: variant.asset_kind === 'video' ? 'video' : 'image',
    removed: false,
  }
}

export function mediaHasAsset(draft, variant) {
  if (!draft) {
    return Boolean(variant?.asset_kind && variant.asset_kind !== 'none' && variant.asset_url)
  }
  if (draft.removed) return false
  if (draft.file) return true
  if ((draft.urlDraft || '').trim()) return true
  return Boolean(draft.kind && draft.kind !== 'none' && draft.url)
}

export function mediaPatchPayload(draft) {
  if (!draft) return {}
  if (draft.removed) return { clear_asset: true }
  if (draft.file) {
    return {
      asset_file: draft.file,
      asset_kind: inferMediaKind('', draft.file) || draft.kind,
      asset_title: draft.file.name,
    }
  }
  const url = (draft.urlDraft || '').trim()
  if (url) {
    return {
      asset_url: url,
      asset_kind: inferMediaKind(url) || draft.kindOverride || 'image',
      asset_title: url,
    }
  }
  return {}
}

function previewKind(draft) {
  if (!draft || draft.removed) return 'none'
  if (draft.file) return inferMediaKind('', draft.file) || 'image'
  if ((draft.urlDraft || '').trim()) return inferMediaKind(draft.urlDraft) || draft.kind || 'image'
  return draft.kind || 'none'
}

function previewSrc(draft) {
  if (!draft || draft.removed) return ''
  if (draft.preview) return draft.preview
  if ((draft.urlDraft || '').trim()) return draft.urlDraft.trim()
  return draft.url || ''
}

export default function VariantMediaEditor({
  variant,
  draft,
  onChange,
  onRemove,
  readOnly = false,
  busy = false,
}) {
  const kind = previewKind(draft)
  const src = previewSrc(draft)
  const showPreview = kind === 'image' || kind === 'video'
  const currentLabel = useMemo(() => {
    if (!draft || draft.removed) return 'No image or video attached.'
    if (draft.file) return `New file: ${draft.file.name}`
    if ((draft.urlDraft || '').trim()) return `New URL: ${draft.urlDraft.trim()}`
    if (draft.kind && draft.kind !== 'none' && draft.url) {
      return `${draft.kind}: ${draft.title || draft.url}`
    }
    return 'No image or video attached.'
  }, [draft])

  useEffect(() => {
    return () => {
      if (draft?.preview) URL.revokeObjectURL(draft.preview)
    }
  }, [draft?.preview])

  if (readOnly) {
    if (!variant.asset_kind || variant.asset_kind === 'none') return null
    return (
      <div className="media-editor">
        <p className="meta">
          Asset: {variant.asset_kind}
          {variant.asset_url ? (
            <>
              {' · '}
              {/^https?:\/\//.test(variant.asset_url) || variant.asset_url.startsWith('/') ? (
                <a href={variant.asset_url} target="_blank" rel="noreferrer">
                  {variant.asset_title || variant.asset_url}
                </a>
              ) : (
                variant.asset_url
              )}
            </>
          ) : null}
        </p>
        {variant.asset_kind === 'image' && variant.asset_url ? (
          <img className="media-preview" src={variant.asset_url} alt={variant.asset_title || 'Post image'} />
        ) : null}
        {variant.asset_kind === 'video' && variant.asset_url ? (
          <video className="media-preview" src={variant.asset_url} controls />
        ) : null}
      </div>
    )
  }

  const setDraft = (patch) => onChange({ ...draft, ...patch })

  return (
    <div className="media-editor">
      <p className="meta">{currentLabel}</p>
      {showPreview && src && kind === 'image' ? (
        <img className="media-preview" src={src} alt={draft?.title || 'Post image'} />
      ) : null}
      {showPreview && src && kind === 'video' ? (
        <video className="media-preview" src={src} controls />
      ) : null}
      {!showPreview && src && draft?.kind && draft.kind !== 'none' && !draft.removed ? (
        <p className="meta">
          Current {draft.kind}:{' '}
          <a href={src} target="_blank" rel="noreferrer">
            {draft.title || src}
          </a>
        </p>
      ) : null}

      <label className="detail-field">
        Replace with image or video file
        <input
          type="file"
          accept="image/*,video/*"
          onChange={(event) => {
            const file = event.target.files?.[0]
            if (!file) return
            if (draft?.preview) URL.revokeObjectURL(draft.preview)
            setDraft({
              file,
              preview: URL.createObjectURL(file),
              urlDraft: '',
              removed: false,
              kind: inferMediaKind('', file) || 'image',
            })
          }}
        />
      </label>
      <label className="detail-field">
        Or paste an image or video URL
        <input
          value={draft?.urlDraft || ''}
          onChange={(event) => {
            if (draft?.preview) URL.revokeObjectURL(draft.preview)
            const urlDraft = event.target.value
            setDraft({
              urlDraft,
              file: null,
              preview: '',
              removed: false,
              kindOverride: inferMediaKind(urlDraft) || draft?.kindOverride || 'image',
            })
          }}
          placeholder="https://example.com/photo.jpg"
        />
      </label>
      {(draft?.urlDraft || '').trim() ? (
        <label className="detail-field">
          Media type
          <select
            value={inferMediaKind(draft.urlDraft) || draft.kindOverride || 'image'}
            onChange={(event) => setDraft({ kindOverride: event.target.value })}
          >
            <option value="image">Image</option>
            <option value="video">Video</option>
          </select>
        </label>
      ) : null}
      <div className="row">
        <button
          className="ghost"
          type="button"
          disabled={busy || !mediaHasAsset(draft, variant)}
          onClick={async () => {
            if (draft?.preview) URL.revokeObjectURL(draft.preview)
            const next = {
              ...draft,
              removed: true,
              file: null,
              preview: '',
              urlDraft: '',
              kind: 'none',
              url: '',
            }
            onChange(next)
            if (onRemove) await onRemove()
          }}
        >
          Remove asset
        </button>
      </div>
    </div>
  )
}
