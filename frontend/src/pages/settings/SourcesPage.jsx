import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { fetchPlugins } from '../../api/dashboard'
import { sourcesApi } from '../../api/resources'
import SourceForm from '../../components/forms/SourceForm'
import { useToast } from '../../context/ToastContext'
import { timeAgo } from '../../utils/format'

export default function SourcesPage() {
  const toast = useToast()
  const queryClient = useQueryClient()
  const { data: pluginsMeta } = useQuery({ queryKey: ['meta', 'plugins'], queryFn: fetchPlugins })
  const { data: sources = [] } = useQuery({ queryKey: ['sources'], queryFn: sourcesApi.list })

  const createMutation = useMutation({
    mutationFn: sourcesApi.create,
    onSuccess: (source) => {
      toast.push(`Added source ${source.name}.`)
      queryClient.invalidateQueries({ queryKey: ['sources'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    },
  })

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }) => sourcesApi.patch(id, { is_active }),
    onSuccess: (source) => {
      const state = source.is_active ? 'on' : 'paused'
      toast.push(`${source.name} is ${state}.`)
      queryClient.invalidateQueries({ queryKey: ['sources'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'summary'] })
    },
  })

  return (
  <>
      <h2>Sources</h2>
      <div className="split">
        <SourceForm
          plugins={pluginsMeta?.source || []}
          onSubmit={(body) => createMutation.mutateAsync(body)}
        />
        <div className="panel">
          {sources.length === 0 && <p className="empty">No sources yet.</p>}
          {sources.map((source) => (
            <div className="item" key={source.id}>
              <div className="row">
                <h3>{source.name}</h3>
                <span className={`pill ${source.is_active ? 'on' : 'off'}`}>{source.is_active ? 'On' : 'Paused'}</span>
                <span className="meta">
                  {source.plugin_name} · every {source.interval}s
                </span>
              </div>
              {source.summary && <p className="summary">{source.summary}</p>}
              <p className="meta">
                {source.last_run_at ? `Last pull ${timeAgo(source.last_run_at)}` : 'Not pulled yet'}
              </p>
              <button
                type="button"
                className="ghost"
                onClick={() =>
                  toggleMutation.mutate({ id: source.id, is_active: !source.is_active })
                }
              >
                {source.is_active ? 'Pause' : 'Turn on'}
              </button>
            </div>
          ))}
        </div>
      </div>
    </>
  )
}