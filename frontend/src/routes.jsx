import { Navigate, Route, Routes } from 'react-router-dom'
import ProtectedRoute from './components/ProtectedRoute'
import AppShell from './components/layout/AppShell'
import ComposePostPage from './pages/ComposePostPage'
import LoginPage from './pages/LoginPage'
import PostDetailPage from './pages/PostDetailPage'
import PostsPage from './pages/PostsPage'
import AccountsPage from './pages/settings/AccountsPage'
import ProvidersPage from './pages/settings/ProvidersPage'
import SourcesPage from './pages/settings/SourcesPage'
import UsersPage from './pages/settings/UsersPage'

export default function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route index element={<Navigate to="/posts" replace />} />
        <Route path="posts" element={<PostsPage />} />
        <Route path="posts/new" element={<ComposePostPage />} />
        <Route path="posts/:id" element={<PostDetailPage />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="accounts" element={<AccountsPage />} />
        <Route path="providers" element={<ProvidersPage />} />
        <Route path="users" element={<UsersPage />} />
        <Route path="settings" element={<Navigate to="/sources" replace />} />
        <Route path="settings/sources" element={<Navigate to="/sources" replace />} />
        <Route path="settings/accounts" element={<Navigate to="/accounts" replace />} />
        <Route path="settings/providers" element={<Navigate to="/providers" replace />} />
        <Route path="settings/users" element={<Navigate to="/users" replace />} />
      </Route>
      <Route path="*" element={<Navigate to="/posts" replace />} />
    </Routes>
  )
}