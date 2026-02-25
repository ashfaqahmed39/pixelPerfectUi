import { useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { toast } from 'react-toastify'
import { Loader2 } from 'lucide-react'
import axios from 'axios'

export default function GoogleCallback() {
  const [searchParams] = useSearchParams()
  const navigate = useNavigate()

  useEffect(() => {
    const handleCallback = async () => {
      const code = searchParams.get('code')
      const state = searchParams.get('state')
      const error = searchParams.get('error')

      // Check for errors from Google
      if (error) {
        toast.error('Google authentication was cancelled or failed')
        navigate('/auth')
        return
      }

      // Validate required parameters
      if (!code || !state) {
        toast.error('Invalid callback parameters')
        navigate('/auth')
        return
      }

      // Verify state matches what we stored
      const storedState = sessionStorage.getItem('google_oauth_state')
      if (state !== storedState) {
        toast.error('Invalid state parameter. Possible security issue.')
        navigate('/auth')
        return
      }

      // Clear stored state
      sessionStorage.removeItem('google_oauth_state')

      try {
        // Exchange code for token
        const response = await fetch(`/api/v1/auth/google/callback?code=${code}&state=${state}`)
        
        if (!response.ok) {
          throw new Error('Failed to authenticate with Google')
        }

        const data = await response.json()
        
        // Store token in localStorage
        localStorage.setItem('auth_token', data.access_token)
        
        // Set axios default header
        axios.defaults.headers.common['Authorization'] = `Bearer ${data.access_token}`
        
        toast.success('Successfully signed in with Google!')
        
        // Redirect to home page - the app will automatically load user info
        window.location.href = '/'
      } catch (error) {
        console.error('Google OAuth callback error:', error)
        toast.error('Failed to complete Google sign-in')
        navigate('/auth')
      }
    }

    handleCallback()
  }, [searchParams, navigate])

  return (
    <div className="min-h-screen flex items-center justify-center bg-gradient-to-br from-violet-50 via-purple-50 to-pink-50">
      <div className="text-center">
        <div className="inline-flex items-center justify-center w-16 h-16 bg-gradient-to-br from-violet-500 to-purple-600 rounded-2xl shadow-lg shadow-purple-500/30 mb-4">
          <Loader2 className="w-8 h-8 text-white animate-spin" />
        </div>
        <h2 className="text-xl font-bold text-gray-900 mb-2">Completing sign-in...</h2>
        <p className="text-gray-500">Please wait while we verify your Google account</p>
      </div>
    </div>
  )
}
