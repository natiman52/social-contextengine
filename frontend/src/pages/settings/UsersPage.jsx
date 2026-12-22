import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { createUser, fetchUsers, updateUser } from '../../api/resources'
import FieldErrors from '../../components/forms/FieldErrors'
import { useToast } from '../../context/ToastContext'

export default function UsersPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { data: users = [] } = useQuery({ queryKey: ['users'], queryFn: fetchUsers })
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [fieldErrors, setFieldErrors] = useState({})
  const [editing, setEditing] = useState(null)
  const [editPassword, setEditPassword] = useState('')

  const createMutation = useMutation({
    mutationFn: createUser,
    onSuccess: (user) => {
      toast.push(`Added user ${user.username}.`)
      setUsername('')
      setPassword('')
      setFieldErrors({})
      queryClient.invalidateQueries({ queryKey: ['users'] })
    },
    onError: (err) => {
      if (err.data && typeof err.data === 'object') {
        const mapped = {}
        Object.entries(err.data).forEach(([key, value]) => {
          if (Array.isArray(value)) mapped[key] = value
        })
        setFieldErrors(mapped)
      }
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, body }) => updateUser(id, body),
    onSuccess: (user) => {
      toast.push(`Saved user ${user.username}.`)
      setEditing(null)
      setEditPassword('')
      queryClient.invalidateQueries({ queryKey: ['users'] })
    },
  })

  const onSubmit = (event) => {
    event.preventDefault()
    createMutation.mutate({ username, password })
  }

  return (
    <>
      <h2>Users</h2>
      <div className="split">
        <form className="panel stack" onSubmit={onSubmit}>
          <h2>Add a user</h2>
          <label>
            Username
            <input value={username} onChange={(e) => setUsername(e.target.value)} required />
            <FieldErrors errors={fieldErrors.username} />
          </label>
          <label>
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required />
            <FieldErrors errors={fieldErrors.password} />
          </label>
          <button className="btn" type="submit" disabled={createMutation.isPending}>
            Add user
          </button>
        </form>
        <div className="panel">
          {users.length === 0 && <p className="empty">No users yet.</p>}
          {users.map((user) => (
            <div className="item" key={user.id}>
              <h3>{user.username}</h3>
              <p className="meta">
                {user.is_staff ? 'Staff' : 'User'} · {user.is_active ? 'active' : 'inactive'}
              </p>
              {editing?.id === user.id ? (
                <form
                  className="stack"
                  onSubmit={(event) => {
                    event.preventDefault()
                    updateMutation.mutate({
                      id: user.id,
                      body: {
                        is_active: editing.is_active,
                        is_staff: editing.is_staff,
                        password: editPassword,
                      },
                    })
                  }}
                >
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={editing.is_active}
                      onChange={(e) => setEditing((prev) => ({ ...prev, is_active: e.target.checked }))}
                    />{' '}
                    Active
                  </label>
                  <label className="check">
                    <input
                      type="checkbox"
                      checked={editing.is_staff}
                      onChange={(e) => setEditing((prev) => ({ ...prev, is_staff: e.target.checked }))}
                    />{' '}
                    Staff
                  </label>
                  <label>
                    New password
                    <input
                      type="password"
                      value={editPassword}
                      onChange={(e) => setEditPassword(e.target.value)}
                      placeholder="Leave empty to keep the current password"
                    />
                  </label>
                  <div className="row">
                    <button className="btn" type="submit" disabled={updateMutation.isPending}>
                      Save user
                    </button>
                    <button className="ghost" type="button" onClick={() => setEditing(null)}>
                      Cancel
                    </button>
                  </div>
                </form>
              ) : (
                <button type="button" className="ghost" onClick={() => setEditing(user)}>
                  Edit
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
