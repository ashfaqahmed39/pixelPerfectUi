import { Check, Info } from 'lucide-react'
import type { AutoLoginValues, GoogleBrowserProfile, PrivateLoginMode, PrivateLoginType } from '../types/comparisonForm'
import GoogleSessionConfiguration from './GoogleSessionConfiguration'
import LoginLocatorPicker from './LoginLocatorPicker'

interface PrivateLoginConfigurationProps {
  websiteUrl: string
  userId?: string
  loginType: PrivateLoginType
  onLoginTypeChange: (type: PrivateLoginType) => void
  showGoogleLogin: boolean
  mode: PrivateLoginMode
  onModeChange: (mode: PrivateLoginMode) => void
  script: string
  onScriptChange: (script: string) => void
  autoValues: AutoLoginValues
  onAutoValuesChange: (values: AutoLoginValues) => void
  googleEmail: string
  googlePassword: string
  googleProfile: GoogleBrowserProfile | null
  googleSetupRequest: number
  onGoogleEmailChange: (value: string) => void
  onGooglePasswordChange: (value: string) => void
  onGoogleProfileChange: (profile: GoogleBrowserProfile | null) => void
}

const inputClass = 'w-full rounded-xl border-2 border-gray-200 bg-gray-50 px-3.5 py-2.5 text-sm text-gray-900 outline-none transition placeholder:text-gray-400 focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100'

export const buildAutoLoginScript = (values: AutoLoginValues): string => {
  const lines = [
    `await page.fill(${JSON.stringify(values.usernameLocator)}, ${JSON.stringify(values.username)});`,
    `await page.fill(${JSON.stringify(values.passwordLocator)}, ${JSON.stringify(values.password)});`,
    `await page.click(${JSON.stringify(values.submitLocator)});`,
  ]
  if (values.postLoginLocator.trim()) {
    lines.push(`await page.waitForSelector(${JSON.stringify(values.postLoginLocator)});`)
  }
  return lines.join('\n')
}

export default function PrivateLoginConfiguration({ websiteUrl, userId, loginType, onLoginTypeChange, showGoogleLogin, mode, onModeChange, script, onScriptChange, autoValues, onAutoValuesChange, googleEmail, googlePassword, googleProfile, googleSetupRequest, onGoogleEmailChange, onGooglePasswordChange, onGoogleProfileChange }: PrivateLoginConfigurationProps) {
  const updateAutoValue = (key: keyof AutoLoginValues, value: string) => onAutoValuesChange({ ...autoValues, [key]: value })

  return (
    <div className="overflow-hidden rounded-2xl border-2 border-emerald-100 bg-white">
      <div className={`grid grid-cols-1 gap-2 border-b border-emerald-100 bg-emerald-50/40 p-2 ${showGoogleLogin ? 'sm:grid-cols-2' : ''}`}>
        <button
          type="button"
          onClick={() => onLoginTypeChange('normal')}
          className={`relative flex items-center gap-3 rounded-xl border-2 p-3 text-left transition ${loginType === 'normal' ? 'border-emerald-500 bg-white shadow-sm' : 'border-transparent bg-white/60 hover:border-emerald-200 hover:bg-white'}`}
        >
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold text-gray-900">Normal Login</span>
            <span className="block text-[11px] text-gray-500">Credentials or script</span>
          </span>
          {loginType === 'normal' && <Check size={16} className="shrink-0 text-emerald-600" />}
        </button>
        {showGoogleLogin && <button
          type="button"
          onClick={() => onLoginTypeChange('google')}
          className={`relative flex items-center gap-3 rounded-xl border-2 p-3 text-left transition ${loginType === 'google' ? 'border-emerald-500 bg-white shadow-sm' : 'border-transparent bg-white/60 hover:border-emerald-200 hover:bg-white'}`}
        >
          <span className="min-w-0 flex-1">
            <span className="block text-sm font-semibold text-gray-900">Continue with Google</span>
            <span className="block text-[11px] text-gray-500">Reuse a saved session</span>
          </span>
          {loginType === 'google' && <Check size={16} className="shrink-0 text-emerald-600" />}
        </button>}
      </div>

      {loginType === 'normal' ? <div>
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-emerald-100 bg-gray-50 px-3 py-2">
        <span className="text-[11px] font-bold uppercase tracking-wide text-gray-500">Login method</span>
        <div className="grid w-full grid-cols-2 rounded-lg bg-gray-200/70 p-1 sm:w-auto sm:min-w-56">
          {(['auto', 'script'] as PrivateLoginMode[]).map((tab) => (
            <button key={tab} type="button" onClick={() => onModeChange(tab)} className={`rounded-md px-4 py-1.5 text-xs font-semibold transition ${mode === tab ? 'bg-white text-emerald-700 shadow-sm' : 'text-gray-600 hover:text-gray-900'}`}>
              {tab === 'auto' ? 'Auto Detect' : 'Script'}
            </button>
          ))}
        </div>
      </div>

      <div className="p-3">
        {mode === 'auto' ? (
          <div className="space-y-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-center gap-1.5">
                <div className="text-sm font-semibold text-gray-800">Target login and workflow</div>
                <div className="group relative">
                  <button type="button" aria-label="Target login and workflow details" aria-describedby="target-login-tooltip" className="flex h-5 w-5 items-center justify-center rounded-full text-emerald-600 outline-none transition hover:bg-emerald-50 focus:bg-emerald-50 focus:ring-2 focus:ring-emerald-200">
                    <Info size={15} />
                  </button>
                  <div id="target-login-tooltip" role="tooltip" className="pointer-events-none absolute left-0 top-full z-20 mt-2 w-64 rounded-xl bg-slate-900 px-3 py-2 text-xs font-normal leading-5 text-white opacity-0 shadow-xl transition-opacity group-hover:opacity-100 group-focus-within:opacity-100 sm:w-72">
                    Open the picker, then select username, password, submit, and optionally a post-login element. Detected values remain editable.
                  </div>
                </div>
              </div>
              <LoginLocatorPicker targetUrl={websiteUrl} values={autoValues} onValuesChange={onAutoValuesChange} />
            </div>
            <div className="grid gap-2.5 sm:grid-cols-2">
              <input value={autoValues.username} onChange={(event) => updateAutoValue('username', event.target.value)} placeholder="Target username or email" autoComplete="username" className={inputClass} />
              <input type="password" value={autoValues.password} onChange={(event) => updateAutoValue('password', event.target.value)} placeholder="Target password" autoComplete="current-password" className={inputClass} />
              <input value={autoValues.usernameLocator} onChange={(event) => updateAutoValue('usernameLocator', event.target.value)} placeholder="Username locator" className={`${inputClass} font-mono text-xs`} />
              <input value={autoValues.passwordLocator} onChange={(event) => updateAutoValue('passwordLocator', event.target.value)} placeholder="Password locator" className={`${inputClass} font-mono text-xs`} />
              <input value={autoValues.submitLocator} onChange={(event) => updateAutoValue('submitLocator', event.target.value)} placeholder="Submit button locator" className={`${inputClass} font-mono text-xs`} />
              <input value={autoValues.postLoginLocator} onChange={(event) => updateAutoValue('postLoginLocator', event.target.value)} placeholder="Post-login locator (optional)" className={`${inputClass} font-mono text-xs`} />
            </div>
          </div>
        ) : (
          <div>
            <label className="mb-2 block text-xs font-medium text-gray-700">Login Script</label>
            <textarea
              value={script}
              onChange={(event) => onScriptChange(event.target.value)}
              placeholder={`await page.getByRole('textbox', { name: 'Email' }).click();
await page.getByRole('textbox', { name: 'Email' }).fill('test@gmail.com');
await page.getByRole('textbox', { name: 'Password' }).click();
await page.getByRole('textbox', { name: 'Password' }).fill('yourPasswordHere');
await page.getByRole('button', { name: 'Sign in' }).click();`}
              rows={5}
              className="w-full rounded-xl border-2 border-gray-200 bg-gray-50 px-4 py-3 font-mono text-xxs text-gray-900 outline-none transition placeholder:text-gray-400 focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100"
              required
            />
            <p className="mt-2 text-xs text-gray-500">INSTRUCTION: Download Playwright CRX web extension then record to get the automatic JS code.</p>
          </div>
        )}
      </div>
      </div> : (
        <GoogleSessionConfiguration
          userId={userId}
          targetUrl={websiteUrl}
          email={googleEmail}
          password={googlePassword}
          profile={googleProfile}
          setupRequest={googleSetupRequest}
          onEmailChange={onGoogleEmailChange}
          onPasswordChange={onGooglePasswordChange}
          onProfileChange={onGoogleProfileChange}
        />
      )}
    </div>
  )
}
