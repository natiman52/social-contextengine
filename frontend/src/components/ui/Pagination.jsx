function pageItems(page, pageCount) {
  if (pageCount <= 7) {
    return Array.from({ length: pageCount }, (_, index) => index + 1)
  }

  const items = [1]
  const start = Math.max(2, page - 1)
  const end = Math.min(pageCount - 1, page + 1)

  if (start > 2) items.push('start-gap')
  for (let current = start; current <= end; current += 1) {
    items.push(current)
  }
  if (end < pageCount - 1) items.push('end-gap')
  items.push(pageCount)
  return items
}

export default function Pagination({ page, pageCount, total, pageSize, onPageChange }) {
  if (!total || pageCount <= 1) return null

  const start = (page - 1) * pageSize + 1
  const end = Math.min(page * pageSize, total)

  return (
    <nav className="pager" aria-label="Posts pagination">
      <p className="meta">
        Showing {start}–{end} of {total}
      </p>
      <div className="pager-controls">
        <button
          type="button"
          className="ghost"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
        >
          Previous
        </button>
        {pageItems(page, pageCount).map((item) =>
          typeof item === 'number' ? (
            <button
              key={item}
              type="button"
              className={item === page ? 'btn' : 'ghost'}
              aria-current={item === page ? 'page' : undefined}
              aria-label={`Page ${item}`}
              onClick={() => onPageChange(item)}
            >
              {item}
            </button>
          ) : (
            <span key={item} className="pager-gap" aria-hidden="true">
              …
            </span>
          ),
        )}
        <button
          type="button"
          className="ghost"
          disabled={page >= pageCount}
          onClick={() => onPageChange(page + 1)}
        >
          Next
        </button>
      </div>
    </nav>
  )
}
