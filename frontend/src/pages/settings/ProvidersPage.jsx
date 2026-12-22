import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchPlugins } from '../../api/dashboard'
import { providersApi } from '../../api/resources'
import ProviderForm from '../../components/forms/ProviderForm'
import { useToast } from '../../context/ToastContext'

export default function ProvidersPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { data: pluginsMeta } = useQuery({ queryKey: ['meta', 'plugins'], queryFn: fetchPlugins })
  const { data: providers = [] } = useQuery({ queryKey: ['providers'], queryFn: providersApi.list })
  const [editing, setEditing] = useState(null)

  const createMutation = useMutation({
    mutationFn: providersApi.create,
    onSuccess: (provider) => {
      toast.push(`Added provider ${provider.name}.`)
      queryClient.invalidateQueries({ queryKey: ['providers'] })
    },
  })

  const updateMutation = useMutation({
    mutationFn: ({ id, body }) => providersApi.patch(id, body),
    onSuccess: (provider) => {
      toast.push(`Saved provider ${provider.name}.`)
      setEditing(null)
      queryClient.invalidateQueries({ queryKey: ['providers'] })
    },
  })

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }) => providersApi.patch(id, { is_active }),
    onSuccess: (provider) => {
      toast.push(`${provider.name} is ${provider.is_active ? 'on' : 'paused'}.`)
      queryClient.invalidateQueries({ queryKey: ['providers'] })
    },
  })

  return (
    <>
      <h2>AI providers</h2>
      <div className="split">
        <ProviderForm
          plugins={pluginsMeta?.ai || []}
          provider={editing}
          onCancel={() => setEditing(null)}
          onSubmit={(body) =>
            editing ? updateMutation.mutateAsync({ id: editing.id, body }) : createMutation.mutateAsync(body)
          }
        />
        <div className="panel">
          {providers.length === 0 && <p className="empty">No providers yet. Drafts need one active provider.</p>}
          {providers.map((provider) => (
            <div className="item" key={provider.id}>
              <div className="row">
                <h3>{provider.name}</h3>
                <span className={`pill ${provider.is_active ? 'on' : 'off'}`}>
                  {provider.is_active ? 'On' : 'Paused'}
                </span>
                <span className="meta">
                  {provider.plugin_name} · priority {provider.priority}
                </span>
              </div>
              {provider.summary && <p className="summary">{provider.summary}</p>}
              <div className="row">
                <button type="button" className="ghost" onClick={() => setEditing(provider)}>
                  Edit
                </button>
                <button
                  type="button"
                  className="ghost"
                  onClick={() => toggleMutation.mutate({ id: provider.id, is_active: !provider.is_active })}
                >
                  {provider.is_active ? 'Pause' : 'Turn on'}
                </button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}
