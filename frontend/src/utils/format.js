import { formatDistanceToNow } from 'date-fns'

export function timeAgo(iso) {
  if (!iso) return ''
  try {
    return `${formatDistanceToNow(new Date(iso), { addSuffix: true })}`
  } catch {
    return ''
  }
}