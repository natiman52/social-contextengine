import { apiRequest } from './client'

export function fetchSummary() {
  return apiRequest('/api/dashboard/summary/')
}

export function fetchPublishLogs(limit = 8) {
  return apiRequest(`/api/publish-logs/?limit=${limit}`)
}

export function runIngestion() {
  return apiRequest('/api/ingestion/run/', { method: 'POST' })
}

export function runSynthesize() {
  return apiRequest('/api/studio/synthesize/', { method: 'POST' })
}

export function fetchPlugins() {
  return apiRequest('/api/meta/plugins/')
}