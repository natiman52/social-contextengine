import { useState } from 'react'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'

export default function LoginPage() {
  const { login, isAuthenticated, isLoading } = useAuth()
  const toast = useToast()
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [errors, setErrors] = useState([])

  if (!isLoading && isAuthenticated) {
    return <Navigate to={location.state?.from || '/'} replace />
  }

  const onSubmit = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setErrors([])
    try {
      await login(username, password)
      toast.push('Sign-in successful.', 'success')
      navigate(location.state?.from || '/', { replace: true })
    } catch (err) {
      const detail = err.data?.non_field_errors || err.data?.detail
      if (Array.isArray(detail)) {
        setErrors(detail)
      } else if (detail) {
        setErrors([detail])
      } else {
        setErrors(['Invalid credentials.'])
      }
      toast.push('Sign-in failed.', 'error')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="login-page">
      <form className="login-box stack" onSubmit={onSubmit}>
        <div>
          <p className="eyebrow">Content Engine</p>
          <h1>Sign in</h1>
        </div>
        {errors.length > 0 && (
          <ul className="errorlist">
            {errors.map((e) => (
              <li key={e}>{e}</li>
            ))}
          </ul>
        )}
        <label>
          Username
          <input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        <button className="btn" type="submit" disabled={submitting}>
          {submitting ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </div>
  )
}