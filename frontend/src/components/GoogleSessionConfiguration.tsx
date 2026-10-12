import { useCallback, useEffect, useState } from 'react'
import axios from 'axios'
import { CheckCircle2, Loader2, RefreshCw, Trash2 } from 'lucide-react'
import { toast } from 'react-toastify'
import type { GoogleBrowserProfile } from '../types/comparisonForm'
import { loadStoredGoogleCredentials, normalizeTargetOrigin, removeStoredGoogleCredentials, saveStoredGoogleCredentials } from '../utils/privateLoginStorage'
import GoogleSessionSetupModal from './GoogleSessionSetupModal'

interface GoogleSessionConfigurationProps {
  userId?: string
  targetUrl: string
  email: string
  password: string
  profile: GoogleBrowserProfile | null
  setupRequest: number
  onEmailChange: (value: string) => void
  onPasswordChange: (value: string) => void
  onProfileChange: (profile: GoogleBrowserProfile | null) => void
}

const inputClass = 'w-full rounded-xl border-2 border-gray-200 bg-gray-50 px-3.5 py-2.5 text-sm text-gray-900 outline-none transition placeholder:text-gray-400 focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100'
const formatDate = (value?: string | null) => value ? new Date(value).toLocaleString() : 'Not yet'

export default function GoogleSessionConfiguration({ userId, targetUrl, email, password, profile, setupRequest, onEmailChange, onPasswordChange, onProfileChange }: GoogleSessionConfigurationProps) {
  const [loading, setLoading] = useState(false)
  const [showSetup, setShowSetup] = useState(false)
  const origin = normalizeTargetOrigin(targetUrl)

  const loadProfile = useCallback(async () => {
    if (!origin) {
      onProfileChange(null)
      return
    }
    setLoading(true)
    try {
      const response = await axios.get<GoogleBrowserProfile>('/api/v1/google-profiles', { params: { target_url: origin } })
      onProfileChange(response.data)
    } catch (error) {
      if (!axios.isAxiosError(error) || error.response?.status !== 404) toast.error('Unable to load the saved Google session.')
      onProfileChange(null)
    } finally {
      setLoading(false)
    }
  }, [onProfileChange, origin])

  useEffect(() => {
    const saved = loadStoredGoogleCredentials(userId, origin)
    onEmailChange(saved.email)
    onPasswordChange(saved.password)
    void loadProfile()
  }, [loadProfile, onEmailChange, onPasswordChange, origin, userId])

  useEffect(() => {
    if (setupRequest > 0) setShowSetup(true)
  }, [setupRequest])

  const remove = async () => {
    if (!profile) return
    setLoading(true)
    try {
      await axios.delete(`/api/v1/google-profiles/${profile.id}`)
      if (userId) removeStoredGoogleCredentials(userId, origin)
      onProfileChange(null)
      toast.success('Saved Google session removed.')
    } catch {
      toast.error('Unable to remove the saved Google session.')
    } finally {
      setLoading(false)
    }
  }

  const canSetup = Boolean(origin && email.trim() && password)
  const closeSetup = useCallback(() => setShowSetup(false), [])
  const completeSetup = useCallback((completedProfile: GoogleBrowserProfile) => {
    if (userId) saveStoredGoogleCredentials(userId, origin, email, password)
    onProfileChange(completedProfile)
    setShowSetup(false)
  }, [email, onProfileChange, origin, password, userId])
  return (
    <div className="space-y-3 p-3">
      <div className="grid gap-2.5 sm:grid-cols-2">
        <input type="email" value={email} onChange={(event) => onEmailChange(event.target.value)} placeholder="Google email" autoComplete="username" className={inputClass} />
        <input type="password" value={password} onChange={(event) => onPasswordChange(event.target.value)} placeholder="Google password" autoComplete="current-password" className={inputClass} />
      </div>
      <button type="button" disabled={!canSetup || loading} onClick={() => setShowSetup(true)} className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-gray-200 disabled:text-gray-500">
        {loading ? <Loader2 size={16} className="animate-spin" /> : <RefreshCw size={16} />} Auto detect and persist session
      </button>

      {profile && (
        <div className={`rounded-xl border-2 p-3 ${profile.status === 'ready' ? 'border-emerald-200 bg-emerald-50/60' : 'border-amber-200 bg-amber-50/60'}`}>
          <div className="flex items-start justify-between gap-3">
            <div>
              <p className="flex items-center gap-1.5 text-sm font-semibold text-gray-900">{profile.status === 'ready' && <CheckCircle2 size={16} className="text-emerald-600" />} Saved session {profile.status === 'ready' ? '· Selected' : ''}</p>
              <p className="mt-1 text-xs text-gray-600">{profile.masked_email}</p>
            </div>
            <span className="rounded-full bg-white px-2 py-1 text-[11px] font-bold uppercase text-gray-600">{profile.status}</span>
          </div>
          <div className="mt-3 grid gap-1 text-[11px] text-gray-500 sm:grid-cols-2">
            <span>Saved: {formatDate(profile.last_saved_at || profile.created_at)}</span>
            <span>Last used: {formatDate(profile.last_used_at)}</span>
          </div>
          {profile.last_error && <p className="mt-2 text-xs text-red-700">{profile.last_error}</p>}
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" disabled={!canSetup} onClick={() => setShowSetup(true)} className="rounded-lg border border-emerald-200 bg-white px-3 py-1.5 text-xs font-semibold text-emerald-700 disabled:opacity-40">{profile.status === 'ready' ? 'Set up again' : 'Continue setup'}</button>
            <button type="button" disabled={loading} onClick={() => void remove()} className="inline-flex items-center gap-1 rounded-lg border border-red-200 bg-white px-3 py-1.5 text-xs font-semibold text-red-700"><Trash2 size={13} /> Remove session</button>
          </div>
        </div>
      )}
      {!profile && !loading && <p className="rounded-xl bg-gray-50 px-3 py-2 text-xs text-gray-500">No saved Google session for this website.</p>}

      {showSetup && canSetup && <GoogleSessionSetupModal targetUrl={targetUrl} email={email} password={password} onClose={closeSetup} onComplete={completeSetup} />}
    </div>
  )
}
