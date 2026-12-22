import { apiRequest } from './client'

export function fetchDrafts(params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      search.set(key, String(value))
    }
  })
  const qs = search.toString()
  return apiRequest(`/api/drafts/${qs ? `?${qs}` : ''}`)
}

export function fetchDraft(bundleId) {
  return apiRequest(`/api/drafts/${bundleId}/`)
}

export function patchVariant(bundleId, variantId, payload) {
  const data = typeof payload === 'string' ? { body: payload } : payload || {}
  if (data.asset_file instanceof File) {
    const form = new FormData()
    if (data.body !== undefined) form.append('body', data.body)
    if (data.asset_kind) form.append('asset_kind', data.asset_kind)
    if (data.asset_title) form.append('asset_title', data.asset_title)
    form.append('asset_file', data.asset_file)
    return apiRequest(`/api/drafts/${bundleId}/variants/${variantId}/`, {
      method: 'PATCH',
      body: form,
    })
  }
  const body = { ...data }
  delete body.asset_file
  return apiRequest(`/api/drafts/${bundleId}/variants/${variantId}/`, {
    method: 'PATCH',
    body,
  })
}

export function approveDraft(bundleId) {
  return apiRequest(`/api/drafts/${bundleId}/approve/`, { method: 'POST' })
}

export function rejectDraft(bundleId) {
  return apiRequest(`/api/drafts/${bundleId}/reject/`, { method: 'POST' })
}

export function approveVariant(bundleId, variantId) {
  return apiRequest(`/api/drafts/${bundleId}/variants/${variantId}/approve/`, { method: 'POST' })
}

export function rejectVariant(bundleId, variantId) {
  return apiRequest(`/api/drafts/${bundleId}/variants/${variantId}/reject/`, { method: 'POST' })
}