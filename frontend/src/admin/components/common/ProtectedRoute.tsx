import { ReactElement } from 'react'
import { Navigate } from 'react-router-dom'
import LoadingScreen from './LoadingScreen'
import { useAuth } from '@/admin/hooks/useAuth'

export default function ProtectedRoute({ children }: { children: ReactElement }) {
  const { isLoading, isAuthenticated, user } = useAuth()

  if (isLoading) {
    return <LoadingScreen label="Checking admin session..." />
  }

  if (!isAuthenticated) {
    return <Navigate to="/admin/login" replace />
  }

  if (user?.role !== 'admin') {
    return <Navigate to="/admin/unauthorized" replace />
  }

  return children
}
