import { ReactNode, createContext, useContext, useEffect, useMemo, useState } from 'react'
import { AuthUser } from '@/admin/types/auth'
import { authService } from '@/admin/services/authService'
import {
  clearStoredToken,
  getStoredToken,
  setAuthFailureHandler,
  setStoredToken,
} from '@/admin/services/http'

interface AuthContextValue {
  user: AuthUser | null
  isLoading: boolean
  isAuthenticated: boolean
  login: (email: string, password: string) => Promise<void>
  logout: () => void
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined)

const redirectToLogin = (reason?: string) => {
  const loginUrl = reason ? `/admin/login?reason=${encodeURIComponent(reason)}` : '/admin/login'
  if (window.location.pathname !== '/admin/login') {
    window.location.href = loginUrl
  }
}

export const AuthProvider = ({ children }: { children: ReactNode }) => {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  const logout = () => {
    clearStoredToken()
    setUser(null)
  }

  const refreshUser = async () => {
    const me = await authService.getCurrentUser()
    if (me.role !== 'admin') {
      throw new Error('You do not have admin access')
    }
    setUser(me)
  }

  const login = async (email: string, password: string) => {
    const loginResponse = await authService.login(email, password)
    setStoredToken(loginResponse.access_token)
    await refreshUser()
  }

  useEffect(() => {
    setAuthFailureHandler((statusCode: number) => {
      logout()
      redirectToLogin(statusCode === 403 ? 'forbidden' : 'expired')
    })

    return () => {
      setAuthFailureHandler(null)
    }
  }, [])

  useEffect(() => {
    const token = getStoredToken()
    if (!token) {
      setIsLoading(false)
      return
    }

    const initialize = async () => {
      try {
        await refreshUser()
      } catch {
        logout()
      } finally {
        setIsLoading(false)
      }
    }

    void initialize()
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isLoading,
      isAuthenticated: Boolean(user),
      login,
      logout,
      refreshUser,
    }),
    [user, isLoading],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export const useAuthContext = () => {
  const context = useContext(AuthContext)
  if (!context) {
    throw new Error('useAuthContext must be used inside AuthProvider')
  }
  return context
}
