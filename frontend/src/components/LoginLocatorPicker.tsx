import { useCallback, useEffect, useState, type MouseEvent } from 'react'
import axios from 'axios'
import { Check, Loader2, MousePointerClick, X } from 'lucide-react'
import { toast } from 'react-toastify'
import type { AutoLoginValues } from '../types/comparisonForm'

type LocatorField = 'username_css' | 'password_css' | 'submit_css' | 'post_login_css'

interface PickerResult {
  step: LocatorField | 'complete'
  selector?: string
  locators: Partial<Record<LocatorField, string>>
  can_complete: boolean
  complete: boolean
}

interface LoginLocatorPickerProps {
  targetUrl: string
  values: AutoLoginValues
  onValuesChange: (values: AutoLoginValues) => void
}

const fieldOrder: LocatorField[] = ['username_css', 'password_css', 'submit_css', 'post_login_css']
const fieldLabels: Record<LocatorField, string> = {
  username_css: 'Username Locator',
  password_css: 'Password Locator',
  submit_css: 'Submit Button Locator',
  post_login_css: 'Post-login Locator (optional)',
}
const errorMessage = (error: unknown) => {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
  }
  return 'Unable to use the login locator picker.'
}

export default function LoginLocatorPicker({ targetUrl, values, onValuesChange }: LoginLocatorPickerProps) {
  const [sessionId, setSessionId] = useState('')
  const [step, setStep] = useState<LocatorField | 'complete'>('username_css')
  const [selectedField, setSelectedField] = useState<LocatorField>('username_css')
  const [locators, setLocators] = useState<Partial<Record<LocatorField, string>>>({})
  const [canComplete, setCanComplete] = useState(false)
  const [screenshotUrl, setScreenshotUrl] = useState('')
  const [opening, setOpening] = useState(false)
  const [working, setWorking] = useState(false)
  const [imageLoading, setImageLoading] = useState(false)

  const releaseScreenshot = useCallback(() => {
    setScreenshotUrl((current) => {
      if (current) URL.revokeObjectURL(current)
      return ''
    })
  }, [])

  const refreshScreenshot = useCallback(async (activeSessionId: string) => {
    setImageLoading(true)
    try {
      const response = await axios.get(`/api/v1/login-locators/${activeSessionId}/screenshot`, { responseType: 'blob' })
      const nextUrl = URL.createObjectURL(response.data)
      setScreenshotUrl((current) => {
        if (current) URL.revokeObjectURL(current)
        return nextUrl
      })
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setImageLoading(false)
    }
  }, [])

  const closePicker = useCallback(async (remote = true) => {
    const activeSessionId = sessionId
    setSessionId('')
    setLocators({})
    setCanComplete(false)
    setStep('username_css')
    setSelectedField('username_css')
    releaseScreenshot()
    if (remote && activeSessionId) {
      await axios.delete(`/api/v1/login-locators/${activeSessionId}`).catch(() => undefined)
    }
  }, [releaseScreenshot, sessionId])

  useEffect(() => () => {
    releaseScreenshot()
    if (sessionId) void axios.delete(`/api/v1/login-locators/${sessionId}`).catch(() => undefined)
  }, [releaseScreenshot, sessionId])

  const openPicker = async () => {
    if (!targetUrl.trim()) {
      toast.error('Enter the website URL before detecting login locators.')
      return
    }
    setOpening(true)
    try {
      const response = await axios.post('/api/v1/login-locators/start', {
        target_url: targetUrl.trim(),
        username: values.username,
        password: values.password,
      })
      setSessionId(response.data.session_id)
      setStep(response.data.step)
      setSelectedField(response.data.step)
      setCanComplete(Boolean(response.data.can_complete))
      setLocators({})
      await refreshScreenshot(response.data.session_id)
      toast.success('Picker opened. Select username, password, submit, and optionally a post-login element.')
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setOpening(false)
    }
  }

  const applyResult = (result: PickerResult) => {
    setStep(result.step)
    setCanComplete(result.can_complete)
    setLocators(result.locators || {})
    if (result.step !== 'complete') setSelectedField(result.step)
    else setSelectedField('post_login_css')
  }

  const syncCredentials = async () => {
    if (!sessionId) return
    try {
      const response = await axios.post<PickerResult>(`/api/v1/login-locators/${sessionId}/values`, {
        username: values.username,
        password: values.password,
      })
      applyResult(response.data)
      await refreshScreenshot(sessionId)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  const clickScreenshot = async (event: MouseEvent<HTMLImageElement>) => {
    if (!sessionId || working) return
    const rect = event.currentTarget.getBoundingClientRect()
    setWorking(true)
    try {
      const response = await axios.post<PickerResult>(`/api/v1/login-locators/${sessionId}/click`, {
        x: event.clientX - rect.left,
        y: event.clientY - rect.top,
        image_width: rect.width,
        image_height: rect.height,
        field: selectedField,
        username: values.username,
        password: values.password,
      })
      applyResult(response.data)
      await refreshScreenshot(sessionId)
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setWorking(false)
    }
  }

  const completePicker = async () => {
    if (!sessionId || !canComplete) return
    setWorking(true)
    try {
      const response = await axios.post<Record<LocatorField, string>>(`/api/v1/login-locators/${sessionId}/complete`, { locators })
      onValuesChange({
        ...values,
        usernameLocator: response.data.username_css || '',
        passwordLocator: response.data.password_css || '',
        submitLocator: response.data.submit_css || '',
        postLoginLocator: response.data.post_login_css || '',
      })
      await closePicker(false)
      toast.success('Login locators detected and populated.')
    } catch (error) {
      toast.error(errorMessage(error))
    } finally {
      setWorking(false)
    }
  }

  const updateLocator = (field: LocatorField, value: string) => {
    setLocators((current) => ({ ...current, [field]: value }))
  }

  const stepLabel: Record<LocatorField | 'complete', string> = {
    username_css: 'Click the username or email input',
    password_css: 'Click the password input',
    submit_css: 'Click the login submit button',
    post_login_css: 'Optionally click a post-login element, or complete detection',
    complete: 'All locators selected',
  }

  return (
    <>
      <button type="button" onClick={openPicker} disabled={opening || !targetUrl.trim()} className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border-2 border-emerald-200 bg-white px-3.5 py-2 text-sm font-semibold text-emerald-700 transition hover:border-emerald-400 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-50">
        {opening ? <Loader2 size={16} className="animate-spin" /> : <MousePointerClick size={16} />}
        {opening ? 'Opening...' : 'Detect locators'}
      </button>

      {sessionId && (
        <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-950/55 p-3 backdrop-blur-sm sm:p-6">
          <div className="flex max-h-[94vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white shadow-2xl">
            <div className="flex flex-col gap-3 border-b border-gray-200 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <h3 className="text-base font-bold text-gray-900">Playwright locator picker</h3>
                <p className="mt-0.5 text-sm text-gray-500">{stepLabel[step]}</p>
              </div>
              <div className="flex items-center justify-end gap-2">
                <button type="button" onClick={completePicker} disabled={!canComplete || working} className="inline-flex items-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:bg-gray-200 disabled:text-gray-500">
                  {working ? <Loader2 size={15} className="animate-spin" /> : <Check size={15} />}
                  Complete detection
                </button>
                <button type="button" aria-label="Close locator picker" onClick={() => void closePicker()} className="rounded-xl border border-gray-200 p-2 text-gray-500 transition hover:bg-gray-100 hover:text-gray-800"><X size={18} /></button>
              </div>
            </div>

            <div className="overflow-y-auto p-4 sm:p-5">
              <div className="mb-4 grid gap-3 rounded-xl border-2 border-emerald-100 bg-emerald-50/60 p-4 md:grid-cols-[190px_1fr_1fr] md:items-center">
                <div>
                  <div className="text-sm font-bold text-gray-900">Target login values</div>
                </div>
                <input value={values.username} onChange={(event) => onValuesChange({ ...values, username: event.target.value })} onBlur={() => void syncCredentials()} placeholder="Target username or email" className="rounded-xl border-2 border-gray-200 bg-white px-3 py-2.5 text-sm outline-none transition focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
                <input type="password" value={values.password} onChange={(event) => onValuesChange({ ...values, password: event.target.value })} onBlur={() => void syncCredentials()} placeholder="Target password" className="rounded-xl border-2 border-gray-200 bg-white px-3 py-2.5 text-sm outline-none transition focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
              </div>

              <div className="grid items-stretch gap-4 lg:grid-cols-[minmax(0,2.2fr)_minmax(280px,1fr)]">
                <div className="relative flex h-full min-h-[360px] w-full items-start justify-center overflow-hidden rounded-2xl border-[2px] border-slate-900 bg-slate-100">
                  {(imageLoading || working) && <div className="absolute inset-0 z-10 flex items-center justify-center gap-2 bg-slate-950/65 text-sm font-medium text-white"><Loader2 size={20} className="animate-spin" /> Updating target page...</div>}
                  {screenshotUrl && <img src={screenshotUrl} alt="Target login page" onClick={clickScreenshot} className="block max-h-full max-w-full cursor-crosshair" />}
                </div>

                <div className="rounded-2xl border-2 border-emerald-100 bg-emerald-50/40 p-3">
                  <h4 className="font-bold text-gray-900">Detected locators</h4>
                  <p className="mb-3 mt-1 text-xs text-gray-500">Live values captured from your clicks.</p>
                  <div className="space-y-2.5">
                    {fieldOrder.map((field) => {
                      const active = selectedField === field
                      const value = locators[field] || ''
                      return (
                        <div key={field} className={`rounded-xl border-2 p-2.5 transition ${active ? 'border-emerald-500 bg-emerald-50' : value ? 'border-emerald-200 bg-white' : 'border-gray-200 bg-white'}`}>
                          <div className="mb-2 flex items-center justify-between gap-2">
                            <span className={`text-[11px] font-bold ${active ? 'text-emerald-700' : 'text-gray-600'}`}>{fieldLabels[field]}</span>
                            <button type="button" disabled={field === 'post_login_css' && !canComplete} onClick={() => setSelectedField(field)} className={`rounded-lg px-3 py-1 text-[11px] font-bold transition disabled:cursor-not-allowed disabled:opacity-40 ${active ? 'bg-emerald-600 text-white' : 'border border-gray-200 bg-white text-emerald-700 hover:bg-emerald-50'}`}>Choose</button>
                          </div>
                          <input value={value} onChange={(event) => updateLocator(field, event.target.value)} placeholder={active ? 'Click this field now' : 'Waiting...'} className="w-full rounded-lg border border-gray-200 bg-gray-50 px-2.5 py-2 font-mono text-xs text-gray-700 outline-none focus:border-emerald-400" />
                        </div>
                      )
                    })}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  )
}
