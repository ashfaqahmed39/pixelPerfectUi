import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'
import axios from 'axios'
import { Check, ChevronDown, ChevronUp, Keyboard, Loader2, MousePointerClick, X } from 'lucide-react'
import { toast } from 'react-toastify'
import type { GoogleBrowserProfile } from '../types/comparisonForm'

interface GoogleSessionSetupModalProps {
  targetUrl: string
  email: string
  password: string
  onComplete: (profile: GoogleBrowserProfile) => void
  onClose: () => void
}

interface SetupStatus {
  setup_id: string
  profile_id: string
  status: 'starting' | 'active' | 'completed' | 'failed' | 'expired' | 'cancelled'
  stage: string
  ready: boolean
  current_url?: string | null
  error?: string | null
}

const apiRoot = '/api/v1/google-profiles/setup'
const errorMessage = (error: unknown, fallback: string) => {
  if (axios.isAxiosError(error) && typeof error.response?.data?.detail === 'string') return error.response.data.detail
  return fallback
}

export default function GoogleSessionSetupModal({ targetUrl, email, password, onComplete, onClose }: GoogleSessionSetupModalProps) {
  const [setupId, setSetupId] = useState('')
  const [status, setStatus] = useState<SetupStatus | null>(null)
  const [frameUrl, setFrameUrl] = useState('')
  const [manualText, setManualText] = useState('')
  const [working, setWorking] = useState(false)
  const completedRef = useRef(false)
  const setupIdRef = useRef('')
  const frameUrlRef = useRef('')
  const mountedRef = useRef(false)
  const deletedRef = useRef(false)
  const pollStartedRef = useRef(false)
  const cleanupTimerRef = useRef<number | null>(null)
  const requestVersionRef = useRef(0)
  const controllerRef = useRef<AbortController | null>(null)
  const refreshRef = useRef<(id: string) => Promise<void>>(async () => undefined)
  const startPromiseRef = useRef<Promise<string> | null>(null)
  const initialRef = useRef({ targetUrl, email, password })
  const callbacksRef = useRef({ onComplete, onClose })
  callbacksRef.current = { onComplete, onClose }

  const replaceFrame = useCallback((next: string) => {
    if (frameUrlRef.current) URL.revokeObjectURL(frameUrlRef.current)
    frameUrlRef.current = next
    setFrameUrl(next)
  }, [])

  const refresh = useCallback(async (id: string) => {
    const version = ++requestVersionRef.current
    const [statusResponse, frameResponse] = await Promise.all([
      axios.get<SetupStatus>(`${apiRoot}/${id}`, { signal: controllerRef.current?.signal }),
      axios.get(`${apiRoot}/${id}/frame?t=${Date.now()}`, {
        responseType: 'blob',
        signal: controllerRef.current?.signal,
      }).catch(() => null),
    ])
    if (!mountedRef.current || version !== requestVersionRef.current) return
    setStatus(statusResponse.data)
    if (frameResponse?.data) replaceFrame(URL.createObjectURL(frameResponse.data))
  }, [replaceFrame])
  refreshRef.current = refresh

  useEffect(() => {
    mountedRef.current = true
    if (cleanupTimerRef.current !== null) window.clearTimeout(cleanupTimerRef.current)
    if (!controllerRef.current || controllerRef.current.signal.aborted) controllerRef.current = new AbortController()

    const deleteOnce = (id: string) => {
      if (!id || deletedRef.current || completedRef.current) return
      deletedRef.current = true
      void axios.delete(`${apiRoot}/${id}`).catch(() => undefined)
    }
    const wait = (milliseconds: number) => new Promise<void>((resolve) => {
      const signal = controllerRef.current?.signal
      const finish = () => {
        window.clearTimeout(timer)
        signal?.removeEventListener('abort', finish)
        resolve()
      }
      const timer = window.setTimeout(finish, milliseconds)
      signal?.addEventListener('abort', finish, { once: true })
    })
    const poll = async (id: string) => {
      while (mountedRef.current && !controllerRef.current?.signal.aborted) {
        try {
          await refreshRef.current(id)
        } catch (error) {
          if (!axios.isCancel(error)) await wait(1000)
        }
        if (!mountedRef.current || controllerRef.current?.signal.aborted) break
        await wait(1000)
      }
    }

    if (!startPromiseRef.current) {
      const initial = initialRef.current
      startPromiseRef.current = axios.post(`${apiRoot}`, {
        target_url: initial.targetUrl,
        email: initial.email,
        password: initial.password,
      }).then((response) => response.data.setup_id)
    }
    void startPromiseRef.current
      .then((id) => {
        setupIdRef.current = id
        if (!mountedRef.current) {
          deleteOnce(id)
          return
        }
        setSetupId(id)
        if (!pollStartedRef.current) {
          pollStartedRef.current = true
          void poll(id)
        }
      })
      .catch((error) => {
        if (axios.isCancel(error) || !mountedRef.current) return
        toast.error(errorMessage(error, 'Unable to start Google session setup.'))
        callbacksRef.current.onClose()
      })
    return () => {
      mountedRef.current = false
      cleanupTimerRef.current = window.setTimeout(() => {
        controllerRef.current?.abort()
        if (frameUrlRef.current) URL.revokeObjectURL(frameUrlRef.current)
        frameUrlRef.current = ''
        deleteOnce(setupIdRef.current)
      }, 0)
    }
  }, [])

  const interact = async (path: string, payload: object) => {
    if (!setupId || working) return
    setWorking(true)
    try {
      const version = ++requestVersionRef.current
      const response = await axios.post(`${apiRoot}/${setupId}/${path}`, payload, {
        signal: controllerRef.current?.signal,
      })
      if (mountedRef.current && version === requestVersionRef.current) {
        setStatus((current) => current ? { ...current, ...response.data } : current)
      }
      await refresh(setupId)
    } catch (error) {
      if (axios.isCancel(error) || !mountedRef.current) return
      toast.error(errorMessage(error, 'Google setup interaction failed.'))
    } finally {
      if (mountedRef.current) setWorking(false)
    }
  }

  const clickFrame = (event: MouseEvent<HTMLImageElement>) => {
    const rect = event.currentTarget.getBoundingClientRect()
    void interact('click', {
      x: event.clientX - rect.left,
      y: event.clientY - rect.top,
      display_width: rect.width,
      display_height: rect.height,
    })
  }

  const complete = async () => {
    if (!setupId || !status?.ready || working) return
    setWorking(true)
    try {
      ++requestVersionRef.current
      const response = await axios.post(`${apiRoot}/${setupId}/complete`, undefined, {
        signal: controllerRef.current?.signal,
      })
      completedRef.current = true
      const now = new Date().toISOString()
      callbacksRef.current.onComplete({
        id: response.data.profile_id,
        target_origin: response.data.target_origin,
        masked_email: response.data.masked_email,
        status: response.data.status,
        created_at: now,
        updated_at: now,
        last_saved_at: now,
      })
      toast.success('Google session saved and ready to use.')
    } catch (error) {
      if (axios.isCancel(error) || !mountedRef.current) return
      toast.error(errorMessage(error, 'Unable to save Google session.'))
      setWorking(false)
    }
  }

  const safeCurrentUrl = (() => {
    try {
      const parsed = new URL(status?.current_url || '')
      return `${parsed.origin}${parsed.pathname}`
    } catch {
      return 'Opening secure browser...'
    }
  })()

  return (
    <div className="fixed inset-0 z-[110] flex items-center justify-center bg-slate-950/60 p-3 backdrop-blur-sm sm:p-6">
      <div className="flex max-h-[96vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-2xl">
        <div className="flex flex-col gap-3 border-b border-gray-200 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="min-w-0">
            <h3 className="font-bold text-gray-900">Set up Google browser session</h3>
            <p className="truncate text-xs text-gray-500">{safeCurrentUrl} · {status?.stage || 'Starting'} · {status?.status || 'starting'}</p>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={complete} disabled={!status?.ready || working} className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-gray-200 disabled:text-gray-500">
              {working ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />} Save and use session
            </button>
             <button type="button" aria-label="Cancel Google setup" onClick={() => callbacksRef.current.onClose()} className="rounded-xl border border-gray-200 p-2 text-gray-500 hover:bg-gray-100"><X size={18} /></button>
          </div>
        </div>

        <div className="grid min-h-0 flex-1 gap-3 overflow-y-auto p-3 lg:grid-cols-[1fr_280px] lg:overflow-hidden">
          <div className="relative flex min-h-[320px] items-center justify-center overflow-auto rounded-xl bg-slate-900 lg:min-h-0">
            {frameUrl ? <img src={frameUrl} onClick={clickFrame} alt="Live Google setup browser" className="max-h-full max-w-full cursor-crosshair object-contain" /> : <Loader2 className="animate-spin text-white" />}
            {working && <div className="absolute inset-0 flex items-center justify-center bg-slate-950/20"><Loader2 className="animate-spin text-white" /></div>}
          </div>
          <div className="space-y-3 overflow-y-auto rounded-xl border border-gray-200 bg-gray-50 p-3">
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Google email</label>
              <input value={email} readOnly className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm text-gray-700" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Google password</label>
              <input value="••••••••••••" readOnly aria-label="Google password masked" className="w-full rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm tracking-widest text-gray-700" />
            </div>
            <div>
              <label className="mb-1 block text-xs font-semibold text-gray-600">Type into focused field</label>
              <div className="flex gap-2">
                <input value={manualText} onChange={(event) => setManualText(event.target.value)} className="min-w-0 flex-1 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm" />
                <button type="button" disabled={!manualText || working} onClick={() => { void interact('type', { text: manualText }); setManualText('') }} className="rounded-lg bg-slate-800 px-3 text-white disabled:opacity-40"><Keyboard size={16} /></button>
              </div>
            </div>
            <div>
              <p className="mb-1.5 text-xs font-semibold text-gray-600">Keys</p>
              <div className="grid grid-cols-2 gap-2">
                {['Enter', 'Tab', 'Backspace', 'Escape'].map((key) => <button key={key} type="button" disabled={working} onClick={() => void interact('key', { key })} className="rounded-lg border border-gray-200 bg-white px-2 py-2 text-xs font-semibold hover:border-emerald-300">{key}</button>)}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" disabled={working} onClick={() => void interact('scroll', { delta_x: 0, delta_y: -500 })} className="inline-flex items-center justify-center gap-1 rounded-lg border border-gray-200 bg-white py-2 text-xs font-semibold"><ChevronUp size={15} /> Scroll up</button>
              <button type="button" disabled={working} onClick={() => void interact('scroll', { delta_x: 0, delta_y: 500 })} className="inline-flex items-center justify-center gap-1 rounded-lg border border-gray-200 bg-white py-2 text-xs font-semibold"><ChevronDown size={15} /> Scroll down</button>
            </div>
            <p className={`rounded-lg px-3 py-2 text-xs ${status?.ready ? 'bg-emerald-100 text-emerald-800' : status?.error ? 'bg-red-100 text-red-700' : 'bg-blue-50 text-blue-700'}`}>
              {status?.error || (status?.ready ? 'Authentication detected. The session can now be saved.' : 'Use the live browser to finish Google authentication.')} <MousePointerClick size={13} className="ml-1 inline" />
            </p>
          </div>
        </div>
      </div>
    </div>
  )
}
