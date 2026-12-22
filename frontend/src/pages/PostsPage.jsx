import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { fetchDrafts } from '../api/drafts'
import { fetchPublishLogs, fetchSummary } from '../api/dashboard'
import PendingBundleCard from '../components/posts/PendingBundleCard'
import PublishLogList from '../components/posts/PublishLogList'
import RecentDecisions from '../components/posts/RecentDecisions'
import Pagination from '../components/ui/Pagination'
import StatCards from '../components/ui/StatCards'

const PAGE_SIZE = 5

function readPage(value) {
  const page = Number.parseInt(value || '1', 10)
  return Number.isFinite(page) && page > 0 ? page : 1
}

export default function PostsPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const page = readPage(searchParams.get('page'))
  const { data: summary } = useQuery({ queryKey: ['dashboard', 'summary'], queryFn: fetchSummary })
  const total = summary?.pending_count ?? 0
  const pageCount = summary ? Math.max(1, Math.ceil(total / PAGE_SIZE) || 1) : page
  const currentPage = summary ? Math.min(page, pageCount) : page
  const offset = (currentPage - 1) * PAGE_SIZE

  const { data: pending = [], isLoading, isFetching } = useQuery({
    queryKey: ['drafts', 'pending', currentPage, PAGE_SIZE],
    queryFn: () =>
      fetchDrafts({
        status: 'PENDING',
        limit: PAGE_SIZE,
        offset,
      }),
    placeholderData: (previous) => previous,
  })
  const { data: recent = [] } = useQuery({
    queryKey: ['drafts', 'recent'],
    queryFn: () => fetchDrafts({ exclude_status: 'PENDING', limit: 8 }),
  })
  const { data: logs = [] } = useQuery({
    queryKey: ['publish-logs'],
    queryFn: () => fetchPublishLogs(8),
  })

  useEffect(() => {
    if (!summary) return
    if (page !== currentPage) {
      const next = new URLSearchParams(searchParams)
      if (currentPage <= 1) next.delete('page')
      else next.set('page', String(currentPage))
      setSearchParams(next, { replace: true })
    }
  }, [summary, page, currentPage, searchParams, setSearchParams])

  const goToPage = (nextPage) => {
    const clamped = Math.min(Math.max(1, nextPage), pageCount)
    const next = new URLSearchParams(searchParams)
    if (clamped <= 1) next.delete('page')
    else next.set('page', String(clamped))
    setSearchParams(next)
    window.scrollTo({ top: 0, behavior: 'smooth' })
  }

  return (
    <>
      <StatCards summary={summary} />
      <section>
        <div className="row" style={{ justifyContent: 'space-between' }}>
          <h2>Posts to allow</h2>
          <Link className="btn mb-2" to="/posts/new">
            New post
          </Link>
        </div>
        {isLoading && <p className="meta">Loading…</p>}
        {!isLoading && pending.length === 0 && (
          <p className="empty">Nothing is waiting. Pull sources, then make drafts.</p>
        )}
        <div className="posts-row">
          <div className="stack">
            {pending.map((bundle) => (
              <PendingBundleCard key={bundle.id} bundle={bundle} />
            ))}
            {!isLoading && (
              <Pagination
                page={currentPage}
                pageCount={pageCount}
                total={total}
                pageSize={PAGE_SIZE}
                onPageChange={goToPage}
              />
            )}
            {isFetching && !isLoading && <p className="meta">Updating…</p>}
          </div>
          <RecentDecisions bundles={recent} />
          <PublishLogList logs={logs} />
        </div>
      </section>
    </>
  )
}
