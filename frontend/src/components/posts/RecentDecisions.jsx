import { Link } from 'react-router-dom'
import { timeAgo } from '../../utils/format'

function bundleLabel(bundle) {
  const statuses = [...new Set((bundle.variants || []).map((variant) => variant.status_label || variant.status))]
  return statuses.join(', ') || 'No variants'
}

export default function RecentDecisions({ bundles = [] }) {
  return (
    <div className="panel">
      <h2>Recent decisions</h2>
      {bundles.length === 0 && <p className="empty">No earlier bundles.</p>}
      {bundles.map((bundle) => (
        <div className="item" key={bundle.id}>
          <span className="pill">{bundleLabel(bundle)}</span>{' '}
          <Link className="bundle-link" to={`/posts/${bundle.id}`}>
            Bundle {bundle.id}
          </Link>
          <p className="meta">
            {bundle.variants
              ?.map((v) => v.publisher_account_key)
              .filter(Boolean)
              .join(', ')}{' '}
            · {timeAgo(bundle.updated_at)}
          </p>
        </div>
      ))}
    </div>
  )
}
