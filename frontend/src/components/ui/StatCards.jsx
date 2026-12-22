export default function StatCards({ summary }) {
  if (!summary) return null
  return (
    <div className="stats">
      <div className="stat">
        <b>{summary.pending_count}</b>
        <span>waiting for a decision</span>
      </div>
      <div className="stat">
        <b>{summary.active_sources}</b>
        <span>sources pulling</span>
      </div>
      <div className="stat">
        <b>{summary.active_accounts}</b>
        <span>accounts active</span>
      </div>
    </div>
  )
}