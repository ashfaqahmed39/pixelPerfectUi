import { Navigate, Route, Routes } from 'react-router-dom'
import ProtectedRoute from '@/admin/components/common/ProtectedRoute'
import { useAuth } from '@/admin/hooks/useAuth'
import { AuthProvider } from '@/admin/context/AuthContext'
import LoadingScreen from '@/admin/components/common/LoadingScreen'
import DashboardPage from '@/admin/pages/DashboardPage'
import LoginPage from '@/admin/pages/LoginPage'
import NotFoundPage from '@/admin/pages/NotFoundPage'
import SettingsPage from '@/admin/pages/SettingsPage'
import UnauthorizedPage from '@/admin/pages/UnauthorizedPage'
import UsersPage from '@/admin/pages/UsersPage'

function AdminRoutes() {
  const { isLoading, isAuthenticated } = useAuth()

  if (isLoading) {
    return <LoadingScreen label="Initializing admin panel..." />
  }

  return (
    <Routes>
      <Route path="/admin/login" element={isAuthenticated ? <Navigate to="/admin/dashboard" replace /> : <LoginPage />} />
      <Route path="/admin/unauthorized" element={<UnauthorizedPage />} />

      <Route
        path="/admin/dashboard"
        element={
          <ProtectedRoute>
            <DashboardPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/admin/users"
        element={
          <ProtectedRoute>
            <UsersPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/admin/settings"
        element={
          <ProtectedRoute>
            <SettingsPage />
          </ProtectedRoute>
        }
      />

      <Route path="/admin" element={<Navigate to={isAuthenticated ? '/admin/dashboard' : '/admin/login'} replace />} />
      <Route path="/admin/" element={<Navigate to={isAuthenticated ? '/admin/dashboard' : '/admin/login'} replace />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}

export default function AdminApp() {
  return (
    <AuthProvider>
      <AdminRoutes />
    </AuthProvider>
  )
}
