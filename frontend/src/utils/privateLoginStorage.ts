import {
  EMPTY_AUTO_LOGIN_VALUES,
  type AutoLoginValues,
  type CachedFormData,
  type PrivateLoginMode,
  type PrivateLoginType,
} from '../types/comparisonForm'

const STORAGE_PREFIX = 'pixel_perfect_private_login_'

export interface StoredPrivateLogin {
  selectedType: PrivateLoginType
  selectedMode: PrivateLoginMode
  auto: AutoLoginValues
  script: string
  googleCredentials: Record<string, { email: string; password: string }>
}

const storageKey = (userId: string) => `${STORAGE_PREFIX}${userId}`

const stringValue = (value: unknown) => typeof value === 'string' ? value : ''

export const normalizeTargetOrigin = (targetUrl: string): string => {
  try {
    const parsed = new URL(targetUrl.trim())
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return ''
    return parsed.origin.toLowerCase()
  } catch {
    return ''
  }
}

export const emptyStoredPrivateLogin = (): StoredPrivateLogin => ({
  selectedType: 'normal',
  selectedMode: 'auto',
  auto: { ...EMPTY_AUTO_LOGIN_VALUES },
  script: '',
  googleCredentials: {},
})

export const loadStoredPrivateLogin = (userId?: string | null): StoredPrivateLogin => {
  if (!userId) return emptyStoredPrivateLogin()
  try {
    const parsed = JSON.parse(localStorage.getItem(storageKey(userId)) || '{}') as Record<string, unknown>
    const auto = typeof parsed.auto === 'object' && parsed.auto ? parsed.auto as Record<string, unknown> : {}
    const rawGoogle = typeof parsed.googleCredentials === 'object' && parsed.googleCredentials
      ? parsed.googleCredentials as Record<string, unknown>
      : {}
    const googleCredentials = Object.fromEntries(Object.entries(rawGoogle).flatMap(([origin, value]) => {
      if (typeof value !== 'object' || !value) return []
      const credential = value as Record<string, unknown>
      const normalizedOrigin = normalizeTargetOrigin(origin)
      return normalizedOrigin ? [[normalizedOrigin, {
        email: stringValue(credential.email),
        password: stringValue(credential.password),
      }]] : []
    }))
    return {
      selectedType: parsed.selectedType === 'google' ? 'google' : 'normal',
      selectedMode: parsed.selectedMode === 'script' ? 'script' : 'auto',
      auto: {
        username: stringValue(auto.username),
        password: stringValue(auto.password),
        usernameLocator: stringValue(auto.usernameLocator),
        passwordLocator: stringValue(auto.passwordLocator),
        submitLocator: stringValue(auto.submitLocator),
        postLoginLocator: stringValue(auto.postLoginLocator),
      },
      script: stringValue(parsed.script),
      googleCredentials,
    }
  } catch {
    return emptyStoredPrivateLogin()
  }
}

export const loadStoredGoogleCredentials = (userId: string | null | undefined, targetUrl: string) => {
  const origin = normalizeTargetOrigin(targetUrl)
  return origin ? loadStoredPrivateLogin(userId).googleCredentials[origin] || { email: '', password: '' } : { email: '', password: '' }
}

export const saveStoredGoogleCredentials = (userId: string, targetUrl: string, email: string, password: string): void => {
  const origin = normalizeTargetOrigin(targetUrl)
  if (!origin || !email.trim() || !password) return
  const stored = loadStoredPrivateLogin(userId)
  stored.selectedType = 'google'
  stored.googleCredentials[origin] = { email: email.trim(), password }
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(stored))
  } catch {
    // Session use must still succeed when browser storage is unavailable.
  }
}

export const removeStoredGoogleCredentials = (userId: string, targetUrl: string): void => {
  const origin = normalizeTargetOrigin(targetUrl)
  if (!origin) return
  const stored = loadStoredPrivateLogin(userId)
  delete stored.googleCredentials[origin]
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(stored))
  } catch {
    // The server profile can still be removed when browser storage is unavailable.
  }
}

export const saveCompletedPrivateLogin = (userId: string, formData: CachedFormData): void => {
  if (!formData.privateLoginEnabled) return
  const stored = loadStoredPrivateLogin(userId)
  stored.selectedType = formData.privateLoginType === 'google' ? 'google' : 'normal'
  if (stored.selectedType === 'google') {
    const origin = normalizeTargetOrigin(formData.googleTargetOrigin || formData.websiteUrl)
    if (origin && formData.googleEmail?.trim() && formData.googlePassword) {
      stored.googleCredentials[origin] = { email: formData.googleEmail.trim(), password: formData.googlePassword }
    }
    try {
      localStorage.setItem(storageKey(userId), JSON.stringify(stored))
    } catch {
      // A completed comparison must not fail because browser storage is unavailable.
    }
    return
  }
  if (!formData.privateLoginMode) return
  stored.selectedMode = formData.privateLoginMode
  if (formData.privateLoginMode === 'auto' && formData.autoLoginValues) {
    stored.auto = { ...formData.autoLoginValues }
  } else if (formData.privateLoginMode === 'script') {
    stored.script = formData.manualLoginScript ?? formData.loginScript ?? ''
  }
  try {
    localStorage.setItem(storageKey(userId), JSON.stringify(stored))
  } catch {
    // A completed comparison must not fail because browser storage is unavailable.
  }
}
