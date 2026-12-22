import { timeAgo } from '../../utils/format'

export default function PublishLogList({ logs = [] }) {
  return (
    <div className="panel">
      <h2>Publish log</h2>
      {logs.length === 0 && <p className="empty">No publish attempts yet.</p>}
      {logs.map((log) => (
        <div className="item" key={log.id}>
          <span className={`pill ${log.status}`}>{log.status_label}</span> {log.account_key}
          <p className="meta">
            {log.external_post_id && <>{log.external_post_id} · </>}
            {timeAgo(log.updated_at)}
            {log.error && (
              <>
                <br />
                {log.error.length > 180 ? `${log.error.slice(0, 177)}…` : log.error}
              </>
            )}
          </p>
        </div>
      ))}
    </div>
  )
}