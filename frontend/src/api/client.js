import axios from 'axios'

const TOKEN_KEY = 'content_engine_token'

export function getToken() {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token) {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token)
  } else {
    localStorage.removeItem(TOKEN_KEY)
  }
}

let onUnauthorized = () => {}

export function registerUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

export const api = axios.create({
  headers: { Accept: 'application/json' },
})

api.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Token ${token}`
  }
  return config
})

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      setToken(null)
      onUnauthorized()
    }
    return Promise.reject(error)
  },
)

function apiErrorMessage(data) {
  if (!data) return 'Request failed'
  if (typeof data === 'string') return data
  if (data.detail) {
    return typeof data.detail === 'string' ? data.detail : String(data.detail)
  }
  if (data.message) return data.message
  const fieldError = Object.values(data).flat().find((value) => typeof value === 'string')
  if (fieldError) return fieldError
  return 'Request failed'
}

export async function apiRequest(path, options = {}) {
  const { method = 'GET', body, headers = {} } = options
  try {
    const response = await api.request({
      url: path,
      method,
      data: body,
      headers,
    })
    if (response.status === 204) {
      return null
    }
    return response.data
  } catch (error) {
    if (!axios.isAxiosError(error)) {
      throw error
    }
    const status = error.response?.status
    const data = error.response?.data
    const err = new Error(apiErrorMessage(data))
    err.status = status
    err.data = data
    throw err
  }
}