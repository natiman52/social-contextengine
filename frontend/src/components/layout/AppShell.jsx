import { NavLink, Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { useToast } from '../../context/ToastContext'
import { fetchSummary, runIngestion, runSynthesize } from '../../api/dashboard'
import { cn } from '../../lib/cn'

function navClass(isActive) {
  return cn(isActive && 'active')
}

export default function AppShell() {
  const { user, logout } = useAuth()
  const toast = useToast()
  const { data: summary } = useQuery({
    queryKey: ['dashboard', 'summary'],
    queryFn: fetchSummary,
  })

  const onPoll = async () => {
    try {
      await runIngestion()
      toast.push('Source pull queued.')
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    }
  }

  const onSynthesize = async () => {
    try {
      await runSynthesize()
      toast.push('Drafting queued. New posts will show up here for approval.')
    } catch (err) {
      toast.push(err.data?.detail || err.message, 'error')
    }
  }

  const onLogout = async () => {
    await logout()
  }

  return (
    <div className="shell">
      <aside className="side">
        <div>
          <p className="eyebrow">Content Engine</p>
          <h1>Dashboard</h1>
          <p className="who">{user?.username}</p>
        </div>
        <nav className="nav" aria-label="Sections">
          <NavLink to="/posts" className={({ isActive }) => navClass(isActive)}>
            Posts <b className="ml-auto font-semibold">{summary?.pending_count ?? '–'}</b>
          </NavLink>
          <NavLink to="/sources" className={({ isActive }) => navClass(isActive)}>
            Sources
          </NavLink>
          <NavLink to="/accounts" className={({ isActive }) => navClass(isActive)}>
            Accounts
          </NavLink>
          <NavLink to="/providers" className={({ isActive }) => navClass(isActive)}>
            Providers
          </NavLink>
          {user?.is_staff && (
            <NavLink to="/users" className={({ isActive }) => navClass(isActive)}>
              Users
            </NavLink>
          )}
        </nav>
        <div className="side-actions">
          <button type="button" className="ghost" onClick={onPoll}>
            Pull sources
          </button>
          <button type="button" className="ghost" onClick={onSynthesize}>
            Make drafts
          </button>
          <a className="ghost" href="/admin/">
            Admin
          </a>
          <button type="button" className="ghost" onClick={onLogout}>
            Log out
          </button>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  )
}