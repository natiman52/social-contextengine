import { apiRequest, setToken } from './client'

export function login(username, password) {
  return apiRequest('/api/auth/login/', {
    method: 'POST',
    body: { username, password },
  }).then((data) => {
    setToken(data.token)
    return data
  })
}

export function logout() {
  return apiRequest('/api/auth/logout/', { method: 'POST' }).finally(() => setToken(null))
}

export function fetchMe() {
  return apiRequest('/api/auth/me/')
}