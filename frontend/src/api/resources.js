import { apiRequest } from './client'

function crud(path) {
  return {
    list: () => apiRequest(path),
    create: (body) => apiRequest(path, { method: 'POST', body }),
    patch: (id, body) => apiRequest(`${path}${id}/`, { method: 'PATCH', body }),
  }
}

export const sourcesApi = crud('/api/sources/')
export const accountsApi = crud('/api/accounts/')
export const providersApi = crud('/api/providers/')

export function connectXAccount(id) {
  return apiRequest(`/api/accounts/${id}/x/connect/`, { method: 'POST' })
}

export function startTelegramLogin(id, body) {
  return apiRequest(`/api/accounts/${id}/telegram/login/start/`, { method: 'POST', body })
}

export function confirmTelegramLogin(id, body) {
  return apiRequest(`/api/accounts/${id}/telegram/login/confirm/`, { method: 'POST', body })
}

export function fetchUsers() {
  return apiRequest('/api/users/')
}

export function createUser(body) {
  return apiRequest('/api/users/', { method: 'POST', body })
}

export function updateUser(id, body) {
  return apiRequest(`/api/users/${id}/`, { method: 'PATCH', body })
}