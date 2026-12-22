import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useContext, useEffect, useMemo } from 'react'
import { fetchMe, login as apiLogin, logout as apiLogout } from '../api/auth'
import { getToken, registerUnauthorizedHandler } from '../api/client'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const queryClient = useQueryClient()
  const token = getToken()

  useEffect(() => {
    registerUnauthorizedHandler(() => {
      queryClient.setQueryData(['auth', 'me'], null)
    })
  }, [queryClient])

  const {
    data: user,
    isLoading,
    isFetching,
    refetch,
  } = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: fetchMe,
    enabled: Boolean(token),
    retry: false,
  })

  const value = useMemo(
    () => ({
      user: user ?? null,
      isAuthenticated: Boolean(user),
      isLoading: Boolean(token) && (isLoading || isFetching),
      async login(username, password) {
        const data = await apiLogin(username, password)
        await queryClient.invalidateQueries({ queryKey: ['auth', 'me'] })
        return data.user
      },
      async logout() {
        await apiLogout()
        queryClient.setQueryData(['auth', 'me'], null)
        queryClient.clear()
      },
      refresh: refetch,
    }),
    [user, token, isLoading, isFetching, queryClient, refetch],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth() {
  return useContext(AuthContext)
}