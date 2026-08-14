import { useAuth } from '../context/AuthContext'
import PortfolioLandingPage from './PortfolioLandingPage'

export default function AuthenticatedPortfolioPage() {
  const { user, isAuthenticated, logout } = useAuth()

  return (
    <PortfolioLandingPage
      user={user}
      isAuthenticated={isAuthenticated}
      onLogout={logout}
    />
  )
}
