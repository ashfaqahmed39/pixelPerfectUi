import { lazy, Suspense, useState, useEffect, useRef } from 'react'
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { AuthProvider, useAuth } from './context/AuthContext'
import PortfolioLandingPage from './components/PortfolioLandingPage'
import SeoHead from './components/SeoHead'
import type { CachedFormData } from './types/comparisonForm'

const AdminApp = lazy(() => import('./admin/App'))
const AuthenticatedPortfolioPage = lazy(() => import('./components/AuthenticatedPortfolioPage'))
const AppStyles = lazy(() => import('./components/AppStyles'))
const AppToasts = lazy(() => import('./components/AppToasts'))
const AuthPage = lazy(() => import('./components/AuthPage'))
const ComparisonForm = lazy(() => import('./components/ComparisonForm'))
const ForgotPasswordPage = lazy(() => import('./components/ForgotPasswordPage'))
const Header = lazy(() => import('./components/Header'))
const HistoryView = lazy(() => import('./components/HistoryView'))
const NotFoundPage = lazy(() => import('./components/NotFoundPage'))
const ReportDisplay = lazy(() => import('./components/ReportDisplay'))
const ResetPasswordPage = lazy(() => import('./components/ResetPasswordPage'))

type AuthView = 'login' | 'forgot-password' | 'reset-password'
const HOME_PATH = '/compare'
const LOGIN_PATH = '/login'

export interface ComparisonResult {
  jobId: string
  status: string
}

function MainApp() {
  const [showHistory, setShowHistory] = useState(false)
  const [cachedFormData, setCachedFormData] = useState<CachedFormData | null>(null)
  const [authView, setAuthView] = useState<AuthView>('login')
  const [resetEmail, setResetEmail] = useState('')
  const [resetToken, setResetToken] = useState('')
  const navigate = useNavigate()
  const location = useLocation()
  const { isAuthenticated, isLoading, user } = useAuth()
  const prevUserIdRef = useRef<string | null>(null)
  const isPortfolio = location.pathname === '/'

  // Check for password reset URL params on mount
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const email = params.get('email')
    const token = params.get('token')
    
    // Check if we have reset params (works with any path or query-only URL)
    if (email && token) {
      setResetEmail(email)
      setResetToken(token)
      setAuthView('reset-password')
      // Clean up URL
      navigate(LOGIN_PATH, { replace: true })
    }
  }, [navigate])

  // Handle Google OAuth callback - just show loading state
  // The actual OAuth exchange happens on the backend when Google redirects
  const [isProcessingOAuth, setIsProcessingOAuth] = useState(false)
  
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const code = params.get('code')
    const state = params.get('state')
    const scope = params.get('scope')
    
    // Check if this is a Google OAuth callback
    if (code && state && scope && (
      window.location.pathname === '/' ||
      window.location.pathname === HOME_PATH ||
      window.location.pathname === LOGIN_PATH
    )) {
      // Prevent double execution
      const oauthProcessed = sessionStorage.getItem('oauth_processing')
      if (oauthProcessed === code) {
        console.log('OAuth already processing, skipping...')
        return
      }
      
      sessionStorage.setItem('oauth_processing', code)
      setIsProcessingOAuth(true)
      console.log('Google OAuth callback detected, processing...')
      
      // Exchange code for token via backend
      const exchangeToken = async () => {
        try {
          const response = await fetch(`/api/v1/auth/google/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`)
          
          if (!response.ok) {
            const errorData = await response.json().catch(() => ({}))
            throw new Error(errorData.detail || 'Failed to authenticate with Google')
          }

          const data = await response.json()
          
          console.log('Received access token, storing and reloading...')
          
          // Store token
          localStorage.setItem('auth_token', data.access_token)
          
          // Clear OAuth processing flag
          sessionStorage.removeItem('oauth_processing')
          
          // Clean up URL
          navigate(HOME_PATH, { replace: true })
          
          // Wait a bit to ensure localStorage is written, then reload
          setTimeout(() => {
            console.log('Reloading page to complete authentication...')
            window.location.href = window.location.origin
          }, 200)
        } catch (error) {
          console.error('Google OAuth error:', error)
          sessionStorage.removeItem('oauth_processing')
          alert('Failed to sign in with Google. Please try again.')
          navigate(HOME_PATH, { replace: true })
          setIsProcessingOAuth(false)
        }
      }
      
      exchangeToken()
    }
  }, [navigate])

  // Clear form data when user changes (login/logout)
  useEffect(() => {
    const currentUserId = user?.id || null
    if (prevUserIdRef.current !== null && prevUserIdRef.current !== currentUserId) {
      // User changed - clear form and report
      setCachedFormData(null)
      setShowHistory(false)
      if (currentUserId) {
        if (location.pathname !== HOME_PATH) {
          navigate(HOME_PATH, { replace: true })
        }
      } else if (location.pathname !== LOGIN_PATH && location.pathname !== '/') {
        navigate(LOGIN_PATH, { replace: true })
      }
    }
    prevUserIdRef.current = currentUserId
  }, [location.pathname, navigate, user])

  const handleComparisonStart = (result: ComparisonResult, formData: CachedFormData) => {
    setCachedFormData(formData)
    navigate(`/comparing-steps/${result.jobId}`, { state: { fromHistory: false } })
  }

  const handleBack = () => {
    navigate(HOME_PATH)
  }

  const handleSelectFromHistory = (jobId: string) => {
    setShowHistory(false)
    navigate(`/result/${jobId}`, { state: { fromHistory: true } })
  }

  // Show loading spinner while checking auth or processing OAuth
  if (isLoading || isProcessingOAuth) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-gray-50 to-gray-100 flex items-center justify-center">
        <div className="text-center">
          <div className="w-12 h-12 border-4 border-primary-200 border-t-primary-600 rounded-full animate-spin mx-auto mb-4" />
          {isProcessingOAuth && <p className="text-gray-600">Completing Google sign-in...</p>}
        </div>
      </div>
    )
  }

  if (location.pathname.startsWith('/admin')) {
    return <Suspense fallback={<PageLoading />}><AppStyles /><AdminApp /></Suspense>
  }

  // Show auth page if not authenticated
  if (!isAuthenticated) {
    if (location.pathname === '/') {
      return <PortfolioLandingPage />
    }

    if (location.pathname !== LOGIN_PATH) {
      return <Navigate to={LOGIN_PATH} replace />
    }

    if (authView === 'forgot-password') {
      return (
        <Suspense fallback={<PageLoading />}>
        <AppStyles />
        <ForgotPasswordPage 
          onBack={() => setAuthView('login')} 
        />
        </Suspense>
      )
    }
    
    if (authView === 'reset-password') {
      return (
        <Suspense fallback={<PageLoading />}>
        <AppStyles />
        <ResetPasswordPage 
          email={resetEmail}
          token={resetToken}
          onBack={() => setAuthView('login')}
          onSuccess={() => setAuthView('login')}
        />
        </Suspense>
      )
    }
    
    return (
      <Suspense fallback={<PageLoading />}>
      <AppStyles />
      <AuthPage 
        onForgotPassword={() => setAuthView('forgot-password')} 
      />
      </Suspense>
    )
  }

  if (location.pathname === '/') {
    return <Suspense fallback={<PageLoading />}><AuthenticatedPortfolioPage /></Suspense>
  }

  // Show main app if authenticated
  return (
    <Suspense fallback={<PageLoading />}>
      {!isPortfolio && <AppStyles />}
    <div className="min-h-screen bg-gradient-to-br from-gray-50 to-gray-100">
      <Header />
      
      <main className="container mx-auto px-4 py-8 max-w-7xl">
        <Routes>
          <Route path="/" element={<PortfolioLandingPage />} />
          <Route path={LOGIN_PATH} element={<Navigate to={HOME_PATH} replace />} />
          <Route
            path={HOME_PATH}
            element={
              <ComparisonForm
                onComparisonStart={handleComparisonStart}
                cachedData={cachedFormData}
                onShowHistory={() => setShowHistory(true)}
              />
            }
          />
          <Route
            path="/comparing-steps/:jobId"
            element={<ReportRoute onBack={handleBack} cachedFormData={cachedFormData} />}
          />
          <Route
            path="/result/:jobId"
            element={<ReportRoute onBack={handleBack} cachedFormData={cachedFormData} />}
          />
          <Route path="/404" element={<NotFoundPage />} />
          <Route path="*" element={<Navigate to="/404" replace />} />
        </Routes>
      </main>

      {/* History Modal */}
      {showHistory && location.pathname === HOME_PATH && (
        <HistoryView
          onSelectJob={handleSelectFromHistory}
          onClose={() => setShowHistory(false)}
        />
      )}
    </div>
    </Suspense>
  )
}

function PageLoading() {
  return <div style={{ minHeight: '100vh', background: '#f9fafb' }} aria-label="Loading" />
}

function RouteToasts() {
  const { pathname } = useLocation()
  if (pathname === '/') return null
  return <Suspense fallback={null}><AppToasts /></Suspense>
}

function ReportRoute({
  onBack,
  cachedFormData
}: {
  onBack: () => void
  cachedFormData: CachedFormData | null
}) {
  const { jobId } = useParams<{ jobId: string }>()
  const location = useLocation()
  const routeState = (location.state as { fromHistory?: boolean } | null) || null

  if (!jobId) {
    return <Navigate to={HOME_PATH} replace />
  }

  return (
    <Suspense fallback={<PageLoading />}><ReportDisplay
      jobId={jobId}
      onBack={onBack}
      fromHistory={Boolean(routeState?.fromHistory)}
      retryFormData={cachedFormData}
    /></Suspense>
  )
}

function App() {
  return (
    <AuthProvider>
      <SeoHead />
      <MainApp />
      <RouteToasts />
    </AuthProvider>
  )
}

export default App
