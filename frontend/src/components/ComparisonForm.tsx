import { useState, useEffect, useRef, useCallback } from 'react'
import { Play, Figma, Globe, Settings, Clock, Sparkles, Palette, Ruler, Type, ChevronDown, ChevronUp, Zap, Info, GitCompareArrows, Smartphone, Monitor, Camera, RefreshCw, Apple, CheckCircle2, Upload, KeyRound, Download, Copy } from 'lucide-react'
import { toast } from 'react-toastify'
import axios from 'axios'
import { trackEvent } from '../analytics/googleAnalytics'
import FigmaOAuth from './FigmaOAuth'
import PrivateLoginConfiguration, { buildAutoLoginScript } from './PrivateLoginConfiguration'
import { useAuth } from '../context/AuthContext'
import { EMPTY_AUTO_LOGIN_VALUES, type AutoLoginValues, type CachedFormData, type GoogleBrowserProfile, type PrivateLoginMode, type PrivateLoginType } from '../types/comparisonForm'
import { loadStoredGoogleCredentials, loadStoredPrivateLogin, normalizeTargetOrigin, saveStoredGoogleCredentials } from '../utils/privateLoginStorage'

interface ComparisonFormProps {
  onComparisonStart: (result: { jobId: string; status: string }, formData: CachedFormData) => void
  cachedData: CachedFormData | null
  onShowHistory?: () => void
}

interface ComparisonFormDefaults {
  default_figma_source: 'link' | 'upload'
  default_implementation_target: ImplementationTarget
  show_crop_screenshot_controls: boolean
  show_crop_figma_status_bar_control: boolean
  default_select_all_crop_controls: boolean
  show_continue_with_google: boolean
}

const COMPONENT_SELECTOR_SUGGESTION_KEY = 'pixel_perfect_component_selector_suggestion'
const LAST_FIGMA_TOKEN_KEY = 'pixel_perfect_last_figma_token'
const LAST_LOGIN_SCRIPT_KEY = 'pixel_perfect_last_login_script'
const LAST_COMPONENT_SELECTOR_KEY = 'pixel_perfect_last_component_selector'
const WEBSITE_URL_HISTORY_KEY = 'pixel_perfect_website_url_history'
const APP_IDENTIFIER_HISTORY_KEY = 'pixel_perfect_app_identifier_history'
const FIGMA_UPLOAD_HISTORY_KEY = 'pixel_perfect_figma_upload_history'
const PRICING_REDIRECT_URL = 'http://localhost:5173/#pricing'
const FORCE_REFRESH_COOLDOWN_PREFIX = 'pixel_perfect_force_refresh_cooldown_'
const CONFIGURED_LOCAL_DAEMON_URL = import.meta.env.VITE_LOCAL_DAEMON_URL || ''
const BROWSER_LOCAL_DAEMON_URLS = Array.from(new Set([
  CONFIGURED_LOCAL_DAEMON_URL && !CONFIGURED_LOCAL_DAEMON_URL.startsWith('/') ? CONFIGURED_LOCAL_DAEMON_URL : '',
  'http://127.0.0.1:8765',
  'http://localhost:8765',
].filter(Boolean))) as string[]

const isLoopbackFrontendHost = () => ['localhost', '127.0.0.1', '::1'].includes(window.location.hostname)

const getLocalDaemonCandidates = () => isLoopbackFrontendHost()
  ? Array.from(new Set([...BROWSER_LOCAL_DAEMON_URLS, CONFIGURED_LOCAL_DAEMON_URL, '/local-daemon'].filter(Boolean)))
  : BROWSER_LOCAL_DAEMON_URLS

type ImplementationTarget = 'website' | 'app'
type AppInputMode = 'capture' | 'upload'
type AppPlatform = 'android' | 'ios'
type AppCaptureSource = 'local' | 'system'
type AppSource = 'upload' | 'installed'
type AppNavigationMode = 'manual' | 'assisted'

type UploadedImageAsset = {
  file_id: string
  filename: string
  upload_path: string
  relative_path: string
  file_type: string
  source_signature?: string
}

interface AppDevice {
  id: string
  name: string
  platform: AppPlatform | string
  width?: number
  height?: number
  density?: number
  densityDpi?: number
  statusBarHeight?: number | null
  bottomBarHeight?: number | null
  state?: string
}

interface LocalDaemonDeviceDiagnostics {
  status?: string
  detail?: string
  command?: string
}

interface LocalDaemonDiagnostics {
  adb?: {
    available?: boolean
    command?: string
    devicesOutput?: string
  }
}

interface UploadedAsset {
  file_id: string
  filename: string
  upload_path: string
  relative_path: string
  file_type: string
}

interface ScrollCaptureResult {
  asset: UploadedAsset
  truncated: boolean
  capturedFrames: number | null
}

interface SystemAndroidSession {
  id: string
  status: string
  device_id: string
  stream_url?: string
  width: number
  height: number
  package_name?: string
  last_error?: string
}

interface SystemAndroidImage {
  preset_id: string
  width: number
  height: number
  image: string
  status: 'not-installed' | 'installing' | 'installed' | 'failed' | string
  installed: boolean
  preinstalled?: boolean
  error?: string
}

const SYSTEM_ANDROID_PRESETS: AppDevice[] = [
  { id: 'android-375', name: 'Android 375', platform: 'android', width: 375, height: 812 },
  { id: 'android-393', name: 'Android 393', platform: 'android', width: 393, height: 852 },
  { id: 'android-412', name: 'Android 412', platform: 'android', width: 412, height: 915 },
  { id: 'android-430', name: 'Android 430', platform: 'android', width: 430, height: 932 },
]

const getStoredAppIdentifierHistory = (): string[] => {
  try {
    const raw = localStorage.getItem(APP_IDENTIFIER_HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.map((value) => (typeof value === 'string' ? value.trim() : '')).filter(Boolean).slice(0, 20)
  } catch {
    return []
  }
}

const saveAppIdentifierHistory = (identifier: string): string[] => {
  const normalized = identifier.trim()
  if (!normalized) return getStoredAppIdentifierHistory()
  const next = [normalized, ...getStoredAppIdentifierHistory().filter((value) => value !== normalized)].slice(0, 20)
  try {
    localStorage.setItem(APP_IDENTIFIER_HISTORY_KEY, JSON.stringify(next))
  } catch {
    // Ignore localStorage failures silently.
  }
  return next
}

const hashTokenForStorage = (token: string): string => {
  let hash = 0
  for (let i = 0; i < token.length; i += 1) {
    hash = (hash << 5) - hash + token.charCodeAt(i)
    hash |= 0
  }
  return Math.abs(hash).toString(16)
}

const getForceRefreshStorageKey = (token: string): string => {
  return `${FORCE_REFRESH_COOLDOWN_PREFIX}${hashTokenForStorage(token.trim())}`
}

const extractFigmaFileKey = (url: string): string => {
  const input = (url || '').trim()
  if (!input) return ''

  try {
    if (input.includes('/file/')) {
      return input.split('/file/')[1]?.split('/')[0] || ''
    }
    if (input.includes('/design/')) {
      return input.split('/design/')[1]?.split('/')[0] || ''
    }
  } catch {
    return ''
  }

  return ''
}

const buildFigmaRequestSignature = (figmaUrl: string, figmaNodeId: string): string => {
  const fileKey = extractFigmaFileKey(figmaUrl)
  if (!fileKey) return ''

  const normalizedNodeId = (figmaNodeId || '').trim().replace(/-/g, ':')
  return `${fileKey}::${normalizedNodeId || '__full__'}`
}

const getTokenCooldownRemaining = (
  token: string,
  figmaUrl: string,
  figmaNodeId: string,
  forceRefresh: boolean,
): number => {
  const normalized = token.trim()
  if (!normalized) return 0

  try {
    const raw = localStorage.getItem(getForceRefreshStorageKey(normalized))
    if (!raw) return 0

    const parsed = JSON.parse(raw) as { expiresAt?: number; lastRequestKey?: string }
    const expiresAt = Number(parsed?.expiresAt || 0)
    if (!Number.isFinite(expiresAt) || expiresAt <= 0) {
      localStorage.removeItem(getForceRefreshStorageKey(normalized))
      return 0
    }

    const remaining = Math.ceil((expiresAt - Date.now()) / 1000)
    if (remaining <= 0) {
      localStorage.removeItem(getForceRefreshStorageKey(normalized))
      return 0
    }

    if (!forceRefresh) {
      const currentSignature = buildFigmaRequestSignature(figmaUrl, figmaNodeId)
      const lastSignature = (parsed?.lastRequestKey || '').trim()
      if (currentSignature && lastSignature && currentSignature === lastSignature) {
        return 0
      }
    }

    return remaining
  } catch {
    return 0
  }
}

const setTokenCooldown = (token: string, figmaUrl: string, figmaNodeId: string, seconds: number): void => {
  const normalized = token.trim()
  if (!normalized || seconds <= 0) return

  try {
    const expiresAt = Date.now() + seconds * 1000
    localStorage.setItem(
      getForceRefreshStorageKey(normalized),
      JSON.stringify({
        expiresAt,
        lastRequestKey: buildFigmaRequestSignature(figmaUrl, figmaNodeId),
      }),
    )
  } catch {
    // Ignore localStorage failures.
  }
}

const formatCooldown = (seconds: number): string => {
  const safe = Math.max(seconds, 0)
  const mins = Math.floor(safe / 60)
  const secs = safe % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

const parseCooldownFromError = (errorDetail: any): { remaining: number; message: string } | null => {
  if (typeof errorDetail === 'string') {
    const match = errorDetail.match(/(\d+)\s*seconds/i)
    if (!match) return null
    const remaining = Number(match[1])
    if (!Number.isFinite(remaining) || remaining <= 0) return null
    return {
      remaining,
      message: `Figma request is rate-limited for this token. Try again in ${formatCooldown(remaining)}.`,
    }
  }

  const remaining = Number(
    errorDetail?.cooldown_remaining_seconds || errorDetail?.error?.cooldown_remaining_seconds || 0,
  )
  if (!Number.isFinite(remaining) || remaining <= 0) return null

  return {
    remaining,
    message:
      errorDetail?.message ||
      errorDetail?.error?.message ||
      `Figma request is rate-limited for this token. Try again in ${formatCooldown(remaining)}.`,
  }
}

const getErrorMessage = (errorDetail: any): string => {
  if (typeof errorDetail === 'string') return errorDetail
  if (typeof errorDetail?.error?.message === 'string') return errorDetail.error.message
  if (typeof errorDetail?.message === 'string') return errorDetail.message
  return 'Failed to start comparison'
}

type CooldownStatusResponse = {
  blocked?: boolean
  can_use_cache?: boolean
  cooldown_remaining_seconds?: number
  cooldown_window_seconds?: number
  reason?: string
  message?: string
}

const getStoredFigmaToken = (): string => {
  try {
    return localStorage.getItem(LAST_FIGMA_TOKEN_KEY) || ''
  } catch {
    return ''
  }
}

const getStoredLoginScript = (): string => {
  try {
    return localStorage.getItem(LAST_LOGIN_SCRIPT_KEY) || ''
  } catch {
    return ''
  }
}

const getStoredComponentSelector = (): string => {
  try {
    return localStorage.getItem(LAST_COMPONENT_SELECTOR_KEY) || ''
  } catch {
    return ''
  }
}

const getStoredWebsiteUrlHistory = (): string[] => {
  try {
    const raw = localStorage.getItem(WEBSITE_URL_HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed
      .map((value) => (typeof value === 'string' ? value.trim() : ''))
      .filter((value) => value.length > 0)
      .slice(0, 10)
  } catch {
    return []
  }
}

const getFigmaUploadHistoryKey = (asset: UploadedImageAsset): string => {
  return asset.source_signature || asset.file_id || asset.relative_path || asset.upload_path || asset.filename
}

const normalizeFigmaUploadHistory = (items: UploadedImageAsset[]): UploadedImageAsset[] => {
  const seen = new Set<string>()
  return items.filter((item) => {
    if (!item || !item.filename) return false
    const key = getFigmaUploadHistoryKey(item)
    if (!key || seen.has(key)) return false
    seen.add(key)
    return true
  }).slice(0, 10)
}

const getStoredFigmaUploadHistory = (): UploadedImageAsset[] => {
  try {
    const raw = localStorage.getItem(FIGMA_UPLOAD_HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return normalizeFigmaUploadHistory(parsed as UploadedImageAsset[])
  } catch {
    return []
  }
}

const saveStoredFigmaUploadHistory = (items: UploadedImageAsset[]) => {
  try {
    localStorage.setItem(FIGMA_UPLOAD_HISTORY_KEY, JSON.stringify(normalizeFigmaUploadHistory(items)))
  } catch {
    // Ignore storage failures; upload itself is already complete.
  }
}

interface SelectorSuggestionPayload {
  selector: string
  autoRetry?: boolean
}

export default function ComparisonForm({ onComparisonStart, cachedData, onShowHistory }: ComparisonFormProps) {
  const { user, refreshUser } = useAuth()
  const [figmaUrl, setFigmaUrl] = useState(cachedData?.figmaUrl || '')
  const [figmaToken, setFigmaToken] = useState(cachedData?.figmaToken || getStoredFigmaToken())
  const [figmaNodeId, setFigmaNodeId] = useState(cachedData?.figmaNodeId || '')
  const [websiteUrl, setWebsiteUrl] = useState(cachedData?.websiteUrl || '')
  const [viewportWidth, setViewportWidth] = useState(cachedData?.viewportWidth || '1440')
  const [viewportHeight, setViewportHeight] = useState(cachedData?.viewportHeight || '1024')
  const [comparisonMode, setComparisonMode] = useState(cachedData?.comparisonMode || 'hybrid')
  const [loading, setLoading] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [forceRefresh, setForceRefresh] = useState(false)
  const [forceRefreshCooldownSeconds, setForceRefreshCooldownSeconds] = useState(0)
  const [cooldownWindowSeconds, setCooldownWindowSeconds] = useState(180)
  const [cooldownTrackingToken, setCooldownTrackingToken] = useState('')
  const [hasOAuthToken, setHasOAuthToken] = useState(false)
  const [useOAuth, setUseOAuth] = useState(true)
  const [enableLogin, setEnableLogin] = useState(false)
  const [loginScript, setLoginScript] = useState(getStoredLoginScript())
  const [privateLoginType, setPrivateLoginType] = useState<PrivateLoginType>(cachedData?.privateLoginType || 'normal')
  const [privateLoginMode, setPrivateLoginMode] = useState<PrivateLoginMode>(cachedData?.privateLoginMode || 'auto')
  const [autoLoginValues, setAutoLoginValues] = useState<AutoLoginValues>(cachedData?.autoLoginValues || { ...EMPTY_AUTO_LOGIN_VALUES })
  const [googleEmail, setGoogleEmail] = useState(cachedData?.googleEmail || '')
  const [googlePassword, setGooglePassword] = useState(cachedData?.googlePassword || '')
  const [googleProfile, setGoogleProfile] = useState<GoogleBrowserProfile | null>(null)
  const [googleSetupRequest, setGoogleSetupRequest] = useState(0)
  const [screenshotMode, setScreenshotMode] = useState<'fullpage' | 'component'>(cachedData?.screenshotMode || 'fullpage')
  const [componentSelector, setComponentSelector] = useState(cachedData?.componentSelector || getStoredComponentSelector())
  const [websiteUrlHistory] = useState<string[]>(getStoredWebsiteUrlHistory())
  const [autoRetryPending, setAutoRetryPending] = useState(false)
  const [autoRetrySelector, setAutoRetrySelector] = useState('')

  const [figmaSource, setFigmaSource] = useState<'link' | 'upload'>('link')
  const [uploadedImage, setUploadedImage] = useState<UploadedImageAsset | null>(null)
  const [uploadingImage, setUploadingImage] = useState(false)
  const [showUploadedFigmaPreview, setShowUploadedFigmaPreview] = useState(false)
  const [figmaUploadHistory, setFigmaUploadHistory] = useState<UploadedImageAsset[]>([])
  const [pendingFigmaHistorySelection, setPendingFigmaHistorySelection] = useState<UploadedImageAsset | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const [websiteSource, setWebsiteSource] = useState<'url' | 'upload'>('url')
  const [uploadedWebsiteImage, setUploadedWebsiteImage] = useState<{
    file_id: string
    filename: string
    upload_path: string
    relative_path: string
    file_type: string
  } | null>(null)
  const [uploadingWebsiteImage, setUploadingWebsiteImage] = useState(false)
  const [showUploadedWebsitePreview, setShowUploadedWebsitePreview] = useState(false)
  const websiteFileInputRef = useRef<HTMLInputElement>(null)
  const [implementationTarget, setImplementationTarget] = useState<ImplementationTarget>('website')
  const [appInputMode, setAppInputMode] = useState<AppInputMode>('capture')
  const [appPlatform, setAppPlatform] = useState<AppPlatform>('android')
  const [appCaptureSource, setAppCaptureSource] = useState<AppCaptureSource>('local')
  const [appSource, setAppSource] = useState<AppSource>('upload')
  const [appNavigationMode, setAppNavigationMode] = useState<AppNavigationMode>('manual')
  const [appDevices, setAppDevices] = useState<AppDevice[]>([])
  const [selectedAppDevice, setSelectedAppDevice] = useState('')
  const [systemDevicePreset, setSystemDevicePreset] = useState('android-375')
  const [customSystemWidth, setCustomSystemWidth] = useState('375')
  const [customSystemHeight, setCustomSystemHeight] = useState('812')
  const [appIdentifier, setAppIdentifier] = useState('')
  const [appIdentifierHistory, setAppIdentifierHistory] = useState<string[]>(getStoredAppIdentifierHistory())
  const [appBuildFile, setAppBuildFile] = useState<File | null>(null)
  const [appCapturedImage, setAppCapturedImage] = useState<UploadedAsset | null>(null)
  const [uploadedAppImage, setUploadedAppImage] = useState<UploadedAsset | null>(null)
  const [uploadingAppImage, setUploadingAppImage] = useState(false)
  const [uploadedFigmaStatusBarHeight, setUploadedFigmaStatusBarHeight] = useState(cachedData?.uploadedFigmaStatusBarHeight || '44')
  const [cropFigmaStatusBar, setCropFigmaStatusBar] = useState(Boolean(cachedData?.cropFigmaStatusBar))
  const [figmaStatusBarHeight, setFigmaStatusBarHeight] = useState(cachedData?.figmaStatusBarHeight || '44')
  const [cropFigmaBottomBar, setCropFigmaBottomBar] = useState(Boolean(cachedData?.cropFigmaBottomBar))
  const [figmaBottomBarHeight, setFigmaBottomBarHeight] = useState(cachedData?.figmaBottomBarHeight || '34')
  const [excludeTopSystemBar, setExcludeTopSystemBar] = useState(false)
  const [excludeBottomSystemBar, setExcludeBottomSystemBar] = useState(false)
  const [statusBarAuto, setStatusBarAuto] = useState(false)
  const [bottomBarAuto, setBottomBarAuto] = useState(false)
  const [detectedStatusBarHeight, setDetectedStatusBarHeight] = useState<number | null>(null)
  const [detectedBottomBarHeight, setDetectedBottomBarHeight] = useState<number | null>(null)
  const [showCropScreenshotControls, setShowCropScreenshotControls] = useState(false)
  const [showContinueWithGoogle, setShowContinueWithGoogle] = useState(true)
  const [showCropFigmaStatusBarControl, setShowCropFigmaStatusBarControl] = useState(false)
  const [appActionLoading, setAppActionLoading] = useState(false)
  const [appCaptureLoading, setAppCaptureLoading] = useState(false)
  const [appScrollCaptureLoading, setAppScrollCaptureLoading] = useState(false)
  const [localDaemonReady, setLocalDaemonReady] = useState(false)
  const [localDaemonUrl, setLocalDaemonUrl] = useState('')
  const [localDaemonDiagnostics, setLocalDaemonDiagnostics] = useState<LocalDaemonDiagnostics | null>(null)
  const [systemAndroidSession, setSystemAndroidSession] = useState<SystemAndroidSession | null>(null)
  const [systemAndroidImages, setSystemAndroidImages] = useState<SystemAndroidImage[]>([])
  const [systemImageLoading, setSystemImageLoading] = useState(false)
  const [showSystemDevicePopup, setShowSystemDevicePopup] = useState(false)
  const [showAppScreenshotPreview, setShowAppScreenshotPreview] = useState(false)
  const [showUploadedAppPreview, setShowUploadedAppPreview] = useState(false)
  const appBuildInputRef = useRef<HTMLInputElement>(null)
  const appUploadInputRef = useRef<HTMLInputElement>(null)
  const formRef = useRef<HTMLFormElement>(null)
  const cooldownStatusRequestRef = useRef(0)

  const applyCooldownStatus = useCallback((token: string, data?: CooldownStatusResponse) => {
    const remaining = Math.max(Number(data?.cooldown_remaining_seconds || 0), 0)
    const windowSeconds = Math.max(Number(data?.cooldown_window_seconds || 0), 0)

    if (token) {
      setCooldownTrackingToken(token)
    }
    setForceRefreshCooldownSeconds(remaining)

    if (windowSeconds > 0) {
      setCooldownWindowSeconds(windowSeconds)
    }

    if (token && remaining > 0) {
      setTokenCooldown(token, figmaUrl, figmaNodeId, remaining)
    }

    return remaining
  }, [figmaUrl, figmaNodeId])

  const comparisonLimit = user?.comparison_limit ?? 0
  const comparisonUsed = user?.comparison_used ?? 0
  const remainingComparisons = Math.max((user?.remaining_comparisons ?? (comparisonLimit - comparisonUsed)), 0)
  const isComparisonLocked = Boolean(user && user.role !== 'admin' && remainingComparisons <= 0)
  const isFreePlanUser = Boolean(user && user.role !== 'admin' && comparisonLimit <= 5)
  const isLocalAppCaptureSource = appCaptureSource === 'local'
  const isSystemAppCaptureSource = appCaptureSource === 'system'
  const selectedAppDeviceDetails = appDevices.find((device) => device.id === selectedAppDevice)
  const canUseAutoStatusBar = appInputMode === 'capture' && isLocalAppCaptureSource && appPlatform === 'android'
  const parsedUploadedFigmaStatusBarHeight = Number(uploadedFigmaStatusBarHeight)
  const activeUploadedFigmaStatusBarHeight = Number.isFinite(parsedUploadedFigmaStatusBarHeight)
    ? Math.max(0, Math.min(200, parsedUploadedFigmaStatusBarHeight))
    : 44
  const parsedFigmaStatusBarHeight = Number(figmaStatusBarHeight)
  const activeFigmaStatusBarHeight = Number.isFinite(parsedFigmaStatusBarHeight)
    ? Math.max(0, Math.min(200, parsedFigmaStatusBarHeight))
    : 44
  const parsedFigmaBottomBarHeight = Number(figmaBottomBarHeight)
  const activeFigmaBottomBarHeight = Number.isFinite(parsedFigmaBottomBarHeight)
    ? Math.max(0, Math.min(200, parsedFigmaBottomBarHeight))
    : 34

  const getLocalDaemonUrls = () => Array.from(new Set([localDaemonUrl, ...getLocalDaemonCandidates()].filter(Boolean)))

  const probeLocalDaemon = async (): Promise<string> => {
    let lastError: any = null
    for (const url of getLocalDaemonUrls()) {
      try {
        await axios.get(`${url}/health`, { timeout: 5000 })
        setLocalDaemonUrl(url)
        return url
      } catch (error: any) {
        lastError = error
      }
    }
    throw lastError
  }

  const getActiveLocalDaemonUrl = async (): Promise<string> => {
    return localDaemonUrl || await probeLocalDaemon()
  }
  const isSystemSessionReady = systemAndroidSession?.status === 'ready'
  const selectedSystemImage = systemAndroidImages.find((image) => image.preset_id === systemDevicePreset)
  const isSelectedSystemImageInstalled = Boolean(selectedSystemImage?.installed || selectedSystemImage?.status === 'installed')

  const redirectToPricing = () => {
    window.location.href = PRICING_REDIRECT_URL
  }

  // Extract node ID from Figma URL
  const extractNodeIdFromUrl = (url: string): string => {
    try {
      const urlObj = new URL(url)
      const nodeId = urlObj.searchParams.get('node-id')
      return nodeId || ''
    } catch {
      return ''
    }
  }

  const handleImageUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return

    const allowedTypes = ['image/png', 'image/jpeg', 'image/svg+xml']
    const allowedExt = ['.png', '.jpg', '.jpeg', '.svg']
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()

    if (!allowedTypes.includes(file.type) || !allowedExt.includes(ext)) {
      toast.error('Please upload PNG, JPG, JPEG or SVG only')
      return
    }

    if (file.size > 50 * 1024 * 1024) {
      toast.error('File size must be lower than 50MB')
      return
    }

    setUploadingImage(true)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await axios.post('/api/v1/upload/image', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      const asset = {
        file_id: res.data.file_id,
        filename: res.data.filename,
        upload_path: res.data.upload_path,
        relative_path: res.data.relative_path,
        file_type: res.data.file_type,
        source_signature: `${file.name}:${file.size}:${file.lastModified}`,
      }
      setUploadedImage(asset)
      updateFigmaUploadHistory(asset)
      toast.success('Image uploaded successfully')
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Upload failed')
    } finally {
      setUploadingImage(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const clearUploadedImage = () => {
    setUploadedImage(null)
    setShowUploadedFigmaPreview(false)
  }

  const updateFigmaUploadHistory = (asset: UploadedImageAsset) => {
    setFigmaUploadHistory((prev) => {
      const key = getFigmaUploadHistoryKey(asset)
      const next = normalizeFigmaUploadHistory([asset, ...prev.filter((item) => getFigmaUploadHistoryKey(item) !== key)])
      saveStoredFigmaUploadHistory(next)
      return next
    })
  }

  const selectFigmaHistoryImage = (asset: UploadedImageAsset) => {
    setUploadedImage(asset)
    setPendingFigmaHistorySelection(null)
    updateFigmaUploadHistory(asset)
  }

  const handleFigmaHistorySelect = (asset: UploadedImageAsset) => {
    if (uploadedImage && getFigmaUploadHistoryKey(uploadedImage) !== getFigmaUploadHistoryKey(asset)) {
      setPendingFigmaHistorySelection(asset)
      return
    }
    selectFigmaHistoryImage(asset)
  }

  const copyCommand = async (command: string) => {
    try {
      await navigator.clipboard.writeText(command)
      toast.success('Command copied')
    } catch {
      toast.error('Copy failed')
    }
  }

  const handleWebsiteImageUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return

    const allowedTypes = ['image/png', 'image/jpeg', 'image/svg+xml']
    const allowedExt = ['.png', '.jpg', '.jpeg', '.svg']
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()

    if (!allowedTypes.includes(file.type) || !allowedExt.includes(ext)) {
      toast.error('Please upload PNG, JPG, JPEG or SVG only')
      return
    }

    if (file.size > 50 * 1024 * 1024) {
      toast.error('File size must be lower than 50MB')
      return
    }

    setUploadingWebsiteImage(true)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await axios.post('/api/v1/upload/image', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      setUploadedWebsiteImage({
        file_id: res.data.file_id,
        filename: res.data.filename,
        upload_path: res.data.upload_path,
        relative_path: res.data.relative_path,
        file_type: res.data.file_type,
      })
      toast.success('Image uploaded successfully')
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Upload failed')
    } finally {
      setUploadingWebsiteImage(false)
      if (websiteFileInputRef.current) websiteFileInputRef.current.value = ''
    }
  }

  const clearUploadedWebsiteImage = () => {
    setUploadedWebsiteImage(null)
    setShowUploadedWebsitePreview(false)
  }

  const handleAppImageUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    if (!file) return

    const allowedTypes = ['image/png', 'image/jpeg', 'image/svg+xml']
    const allowedExt = ['.png', '.jpg', '.jpeg', '.svg']
    const ext = file.name.slice(file.name.lastIndexOf('.')).toLowerCase()

    if (!allowedTypes.includes(file.type) || !allowedExt.includes(ext)) {
      toast.error('Please upload PNG, JPG, JPEG or SVG only')
      return
    }

    if (file.size > 50 * 1024 * 1024) {
      toast.error('File size must be lower than 50MB')
      return
    }

    setUploadingAppImage(true)

    const formData = new FormData()
    formData.append('file', file)

    try {
      const res = await axios.post('/api/v1/upload/image', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })

      setUploadedAppImage({
        file_id: res.data.file_id,
        filename: res.data.filename,
        upload_path: res.data.upload_path,
        relative_path: res.data.relative_path,
        file_type: res.data.file_type,
      })
      toast.success('App screenshot uploaded successfully')
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Upload failed')
    } finally {
      setUploadingAppImage(false)
      if (appUploadInputRef.current) appUploadInputRef.current.value = ''
    }
  }

  const clearUploadedAppImage = () => {
    setUploadedAppImage(null)
    setShowUploadedAppPreview(false)
  }

  const uploadScreenshotBlob = async (blob: Blob, filename: string): Promise<UploadedAsset> => {
    const file = new File([blob], filename, { type: 'image/png' })
    const formData = new FormData()
    formData.append('file', file)
    const response = await fetch('/api/v1/upload/image', {
      method: 'POST',
      body: formData,
    })
    const data = await response.json().catch(() => ({}))
    if (!response.ok) throw new Error(data.detail || `Screenshot upload failed with HTTP ${response.status}`)
    return {
      file_id: data.file_id,
      filename: data.filename,
      upload_path: data.upload_path,
      relative_path: data.relative_path,
      file_type: data.file_type,
    }
  }

  const installViaLocalDaemon = async (formData: FormData) => {
    const daemonUrl = await getActiveLocalDaemonUrl()
    return axios.post(`${daemonUrl}/install`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 180000,
    })
  }

  const launchViaLocalDaemon = async (identifier: string) => {
    const daemonUrl = await getActiveLocalDaemonUrl()
    const payload: { platform: AppPlatform; device_id: string; app_id?: string } = {
      platform: appPlatform,
      device_id: selectedAppDevice,
    }
    if (identifier) payload.app_id = identifier
    return axios.post(`${daemonUrl}/launch`, payload)
  }

  const captureViaLocalDaemon = async (): Promise<{
    asset: UploadedAsset
    statusBarHeight: number | null
    bottomBarHeight: number | null
  }> => {
    const daemonUrl = await getActiveLocalDaemonUrl()
    const res = await axios.post(`${daemonUrl}/screenshot`, {
      platform: appPlatform,
      device_id: selectedAppDevice,
      detect_system_bars: appPlatform === 'android',
    }, { responseType: 'blob', timeout: 60000 })
    const detectedStatusHeight = Number(res.headers['x-pixel-perfect-status-bar-height'])
    const detectedBottomHeight = Number(res.headers['x-pixel-perfect-bottom-bar-height'])
    return {
      asset: await uploadScreenshotBlob(res.data, `${appPlatform}-app-screenshot.png`),
      statusBarHeight: Number.isFinite(detectedStatusHeight) && detectedStatusHeight > 0 ? detectedStatusHeight : null,
      bottomBarHeight: Number.isFinite(detectedBottomHeight) && detectedBottomHeight > 0 ? detectedBottomHeight : null,
    }
  }

  const createAutoCroppedAppImage = async (): Promise<UploadedAsset> => {
    if (!appCapturedImage) {
      throw new Error('Capture a Local Android screenshot first.')
    }

    const res = await axios.post('/api/v1/app/local/crop-system-bars', {
      relative_path: appCapturedImage.relative_path || appCapturedImage.upload_path,
      status_bar_height: statusBarAuto ? detectedStatusBarHeight : null,
      bottom_bar_height: bottomBarAuto ? detectedBottomBarHeight : null,
    })
    return {
      file_id: res.data.file_id,
      filename: res.data.filename,
      upload_path: res.data.upload_path,
      relative_path: res.data.relative_path,
      file_type: res.data.file_type,
    }
  }

  const captureScrollViaLocalDaemon = async (): Promise<ScrollCaptureResult> => {
    const daemonUrl = await getActiveLocalDaemonUrl()
    const res = await axios.post(`${daemonUrl}/screenshot`, {
      platform: appPlatform,
      device_id: selectedAppDevice,
      mode: 'scroll',
    }, { responseType: 'blob', timeout: 300000 })
    const asset = await uploadScreenshotBlob(res.data, `${appPlatform}-full-page-screenshot.png`)
    const parsedFrames = Number.parseInt(String(res.headers['x-pixel-perfect-captured-frames'] || ''), 10)
    return {
      asset,
      truncated: res.headers['x-pixel-perfect-capture-truncated'] === 'true',
      capturedFrames: Number.isFinite(parsedFrames) ? parsedFrames : null,
    }
  }

  const loadSystemImages = async () => {
    try {
      const res = await axios.get('/api/v1/app/system/images', { timeout: 30000 })
      setSystemAndroidImages(res.data.images || [])
      return res.data.images || []
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to load system device images')
      return []
    }
  }

  const pollSystemImage = async (presetId: string) => {
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 5000))
      const images = await loadSystemImages()
      const image = images.find((item: SystemAndroidImage) => item.preset_id === presetId)
      if (image?.status === 'installed' || image?.installed) {
        toast.success('Device image installed')
        return
      }
      if (image?.status === 'failed') {
        toast.error(image.error || 'Device image install failed')
        return
      }
    }
    toast.error('Device image is still installing. Check status again later.')
  }

  const installSystemDeviceImage = async () => {
    setSystemImageLoading(true)
    try {
      const res = await axios.post('/api/v1/app/system/images/install', { preset_id: systemDevicePreset }, { timeout: 30000 })
      await loadSystemImages()
      if (res.data.image?.status === 'installed') {
        toast.success('Device image installed')
      } else {
        toast.info('Device image install started')
        pollSystemImage(systemDevicePreset)
      }
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to install device image')
    } finally {
      setSystemImageLoading(false)
    }
  }

  const pollSystemSession = async (sessionId: string) => {
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 5000))
      try {
        const res = await axios.get(`/api/v1/app/system/session/${sessionId}`, { timeout: 30000 })
        const session = res.data.session as SystemAndroidSession
        setSystemAndroidSession(session)
        setSelectedAppDevice(session?.device_id || '')
        if (session?.status === 'ready') {
          toast.success('System device is ready')
          return
        }
        if (session?.status === 'failed') {
          toast.error('System device failed to start')
          return
        }
      } catch (error: any) {
        toast.error(error?.response?.data?.detail || 'Failed to check system device status')
        return
      }
    }
    toast.error('System device is still starting. Try refreshing session status later.')
  }

  const startSystemDevice = async () => {
    if (!isSelectedSystemImageInstalled) {
      toast.error('Install this device image first')
      return
    }
    setAppActionLoading(true)
    try {
      const preset = SYSTEM_ANDROID_PRESETS.find((item) => item.id === systemDevicePreset)
      const width = preset?.width || Number(customSystemWidth) || 375
      const height = preset?.height || Number(customSystemHeight) || 812
      const res = await axios.post('/api/v1/app/system/session/start', {
        preset_id: systemDevicePreset,
        width,
        height,
      }, { timeout: 240000 })
      setSystemAndroidSession(res.data.session)
      setSelectedAppDevice(res.data.session?.device_id || '')
      if (res.data.session?.status === 'ready') {
        toast.success(`System device ready (${width} x ${height})`)
      } else {
        toast.info(`System device is starting (${res.data.session?.status || 'starting'})`)
        pollSystemSession(res.data.session.id)
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to start system device')
    } finally {
      setAppActionLoading(false)
    }
  }

  const getUploadedAssetUrl = (asset: UploadedAsset | null): string => {
    if (!asset) return ''
    const value = asset.relative_path || asset.upload_path || ''
    if (!value) return ''
    if (/^https?:\/\//i.test(value) || value.startsWith('/')) return value
    return `/${value}`
  }

  const getLocalDaemonErrorMessage = (error: any): string => {
    if (error?.response?.data?.detail) return error.response.data.detail
    if (error?.code === 'ERR_NETWORK') return 'Local Device Helper is not running on this computer. Start the helper, then click Connect again.'
    if (error?.code === 'ECONNABORTED') return 'Local Device Helper did not respond in time. Wait for the simulator to finish starting, then click Connect again.'
    return 'Local Device Helper is not reachable on this computer.'
  }

  const getNoDeviceMessage = (diagnostics?: LocalDaemonDeviceDiagnostics): string => {
    if (diagnostics?.status === 'adb_not_found') return 'Android SDK platform-tools adb was not found on this computer.'
    if (diagnostics?.status === 'xcrun_not_available') return 'Xcode command line tools xcrun was not found on this computer.'
    if (diagnostics?.detail) return diagnostics.detail
    return appPlatform === 'android'
      ? 'No Android emulator or USB device is visible to adb on this computer.'
      : 'No iOS simulator is available on this computer.'
  }

  const loadLocalDaemonDiagnostics = async (daemonUrl = localDaemonUrl) => {
    if (!daemonUrl) return null
    try {
      const res = await axios.get(`${daemonUrl}/diagnostics`, { timeout: 10000 })
      setLocalDaemonDiagnostics(res.data)
      return res.data as LocalDaemonDiagnostics
    } catch {
      setLocalDaemonDiagnostics(null)
      return null
    }
  }

  const checkLocalDaemon = async () => {
    setAppActionLoading(true)
    try {
      const activeLocalDaemonUrl = await probeLocalDaemon()
      await loadLocalDaemonDiagnostics(activeLocalDaemonUrl)
      const devices = await loadAppDevices('local', activeLocalDaemonUrl, false, true)
      if (!devices.length) {
        setLocalDaemonReady(false)
        toast.warn(`Local helper is running, but ${getNoDeviceMessage({ detail: appPlatform === 'android' ? 'adb cannot see any Android device on this computer.' : 'no iOS simulator is available on this computer.' })}`)
        return
      }
      setLocalDaemonReady(true)
      toast.success('Local daemon connected')
    } catch (error: any) {
      setLocalDaemonReady(false)
      toast.error(getLocalDaemonErrorMessage(error))
    } finally {
      setAppActionLoading(false)
    }
  }

  const loadAppDevices = async (source: AppCaptureSource = appCaptureSource, daemonUrl = localDaemonUrl, showNoDeviceToast = true, throwOnError = false): Promise<AppDevice[]> => {
    setAppActionLoading(true)
    try {
      if (source === 'local') {
        const res = await axios.get(`${daemonUrl}/devices`, { params: { platform: appPlatform }, timeout: appPlatform === 'ios' ? 30000 : 20000 })
        const devices = (res.data.devices || [])
          .filter((device: AppDevice) => device.platform === appPlatform)
          .sort((a: AppDevice, b: AppDevice) => appPlatform === 'ios' ? Number(b.state === 'Booted') - Number(a.state === 'Booted') : 0)
        setAppDevices(devices)
        setSelectedAppDevice(devices[0]?.id || '')
        if (!devices.length && showNoDeviceToast) toast.info(getNoDeviceMessage(res.data.diagnostics?.[appPlatform]))
        return devices
      } else {
        const res = await axios.get('/api/v1/app/system/devices')
        const presets = res.data.presets || SYSTEM_ANDROID_PRESETS
        setAppDevices(presets)
        setSystemDevicePreset(presets[0]?.id || 'android-375')
        return presets
      }
    } catch (err: any) {
      if (throwOnError) throw err
      toast.error(source === 'local' ? getLocalDaemonErrorMessage(err) : (err?.response?.data?.detail || 'Failed to load devices'))
      return []
    } finally {
      setAppActionLoading(false)
    }
  }

  const installAppBuild = async () => {
    if (!appBuildFile) {
      toast.error('Please choose a build file first')
      return
    }
    if (appCaptureSource === 'local' && !selectedAppDevice) {
      toast.error(`Connect a local ${appPlatform === 'android' ? 'Android device' : 'iOS simulator'} before installing the build.`)
      return
    }

    setAppActionLoading(true)
    try {
      const formData = new FormData()
      formData.append('file', appBuildFile)
      let installedAppId = ''

      if (appCaptureSource === 'local') {
        formData.append('platform', appPlatform)
        formData.append('device_id', selectedAppDevice)
        const res = await installViaLocalDaemon(formData)
        const detectedAppId = (res.data?.app_id || res.data?.package_name || res.data?.bundle_id || '').trim()
        installedAppId = detectedAppId
        if (detectedAppId) {
          setAppIdentifier(detectedAppId)
          setAppIdentifierHistory(saveAppIdentifierHistory(detectedAppId))
        }
      } else {
        if (!isSystemSessionReady) {
          toast.error('Start the system device first')
          return
        }
        const res = await axios.post('/api/v1/app/system/session/install', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          params: { session_id: systemAndroidSession.id, package_name: appIdentifier.trim() || undefined },
          timeout: 180000,
        })
        const detectedAppId = (res.data?.app_id || res.data?.package_name || res.data?.app?.package_name || '').trim()
        installedAppId = detectedAppId
        if (detectedAppId) {
          setAppIdentifier(detectedAppId)
          setAppIdentifierHistory(saveAppIdentifierHistory(detectedAppId))
        }
        if (res.data?.session) setSystemAndroidSession(res.data.session)
      }

      toast.success('App installed')
      if (appCaptureSource === 'local' && appPlatform === 'android' && !installedAppId) {
        toast.info('Package name could not be auto-detected. Enter it once to launch this app.')
      }
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to install app')
    } finally {
      setAppActionLoading(false)
    }
  }

  const launchApp = async () => {
    const identifier = appIdentifier.trim()
    if (appCaptureSource === 'local' && !selectedAppDevice) {
      toast.error(`Connect a local ${appPlatform === 'android' ? 'Android device' : 'iOS simulator'} before launching the app.`)
      return
    }
    if (!identifier && appSource !== 'upload') {
      toast.error(appPlatform === 'android' ? 'Enter Android package name' : 'Enter iOS bundle id')
      return
    }

    setAppActionLoading(true)
    try {
      if (appCaptureSource === 'local') {
        await launchViaLocalDaemon(identifier)
      } else {
        if (!isSystemSessionReady) {
          toast.error('Start the system device first')
          return
        }
        const res = await axios.post('/api/v1/app/system/session/launch', {
          session_id: systemAndroidSession.id,
          package_name: identifier || null,
        })
        if (res.data?.session) setSystemAndroidSession(res.data.session)
      }

      toast.success('App launched')
      if (identifier) setAppIdentifierHistory(saveAppIdentifierHistory(identifier))
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to launch app')
    } finally {
      setAppActionLoading(false)
    }
  }

  const captureAppScreenshot = async () => {
    if (appCaptureSource === 'local' && !selectedAppDevice) {
      toast.error(`Connect a local ${appPlatform === 'android' ? 'Android device' : 'iOS simulator'} before capturing a screenshot.`)
      return
    }
    setAppActionLoading(true)
    setAppCaptureLoading(true)
    setDetectedStatusBarHeight(null)
    setDetectedBottomBarHeight(null)
    try {
      let asset: UploadedAsset
      if (appCaptureSource === 'local') {
        const captured = await captureViaLocalDaemon()
        asset = captured.asset
        if (appPlatform === 'android') {
          setDetectedStatusBarHeight(captured.statusBarHeight)
          setDetectedBottomBarHeight(captured.bottomBarHeight)
        }
      } else {
        if (!isSystemSessionReady) {
          toast.error('Start the system device first')
          return
        }
        const res = await axios.post('/api/v1/app/system/session/capture', {
          session_id: systemAndroidSession.id,
        })
        asset = {
          file_id: res.data.file_id,
          filename: res.data.filename,
          upload_path: res.data.upload_path,
          relative_path: res.data.relative_path,
          file_type: res.data.file_type,
        }
        if (res.data?.session) setSystemAndroidSession(res.data.session)
      }

      setAppCapturedImage(asset)
      toast.success('App screenshot captured')
    } catch (err: any) {
      toast.error(err?.response?.data?.detail || 'Failed to capture screenshot')
    } finally {
      setAppCaptureLoading(false)
      setAppActionLoading(false)
    }
  }

  const captureAppScrollScreenshot = async () => {
    if (!selectedAppDevice) {
      toast.error(`Connect a local ${appPlatform === 'android' ? 'Android device' : 'iOS simulator'} before capturing a scroll screenshot.`)
      return
    }
    setAppActionLoading(true)
    setAppCaptureLoading(true)
    setAppScrollCaptureLoading(true)
    try {
      const capture = await captureScrollViaLocalDaemon()
      if (appPlatform === 'android') {
        setDetectedStatusBarHeight(selectedAppDeviceDetails?.statusBarHeight || null)
        setDetectedBottomBarHeight(selectedAppDeviceDetails?.bottomBarHeight || null)
      }
      setAppCapturedImage(capture.asset)
      if (capture.truncated) {
        toast.warn(`More scrollable content was detected. The screenshot contains the first ${capture.capturedFrames || 30} frames only.`)
      } else {
        toast.success('Full-page screenshot captured')
      }
    } catch (err: any) {
      let detail = err?.response?.data?.detail
      if (!detail && err?.response?.data instanceof Blob) {
        try {
          detail = JSON.parse(await err.response.data.text())?.detail
        } catch {
          detail = ''
        }
      }
      toast.error(detail || err?.message || 'Failed to capture full-page screenshot')
    } finally {
      setAppScrollCaptureLoading(false)
      setAppCaptureLoading(false)
      setAppActionLoading(false)
    }
  }

  // Auto-extract node ID when URL changes
  useEffect(() => {
    if (figmaUrl) {
      const extractedNodeId = extractNodeIdFromUrl(figmaUrl)
      // Always update node ID when URL changes (even if there's an existing one)
      setFigmaNodeId(extractedNodeId)
    } else {
      // Clear node ID when URL is cleared
      setFigmaNodeId('')
    }
  }, [figmaUrl])

  useEffect(() => {
    setFigmaUploadHistory(getStoredFigmaUploadHistory())
  }, [])

  useEffect(() => {
    if (cachedData) return
    const stored = loadStoredPrivateLogin(user?.id)
    setPrivateLoginType(stored.selectedType)
    setPrivateLoginMode(stored.selectedMode)
    setAutoLoginValues(stored.auto)
    setLoginScript(stored.script || getStoredLoginScript())
  }, [cachedData, user?.id])

  // Restore cached data when it changes
  useEffect(() => {
    if (cachedData) {
      setFigmaUrl(cachedData.figmaUrl)
      setFigmaToken(cachedData.figmaToken || getStoredFigmaToken())
      setFigmaNodeId(cachedData.figmaNodeId || '')
      setWebsiteUrl(cachedData.websiteUrl)
      setViewportWidth(cachedData.viewportWidth)
      setViewportHeight(cachedData.viewportHeight)
      setComparisonMode(cachedData.comparisonMode)
      setImplementationTarget(cachedData.implementationTarget || 'website')
      setScreenshotMode(cachedData.screenshotMode || 'fullpage')
      setComponentSelector(cachedData.componentSelector || getStoredComponentSelector())
      const storedPrivateLogin = loadStoredPrivateLogin(user?.id)
      const storedGoogleCredentials = loadStoredGoogleCredentials(user?.id, cachedData.googleTargetOrigin || cachedData.websiteUrl)
      const restoredLoginScript = (
        cachedData.manualLoginScript
        || (cachedData.privateLoginMode === 'script' ? cachedData.loginScript : '')
        || storedPrivateLogin.script
        || ''
      ).trim()
      const fallbackScript = getStoredLoginScript().trim()
      const finalScript = restoredLoginScript || fallbackScript
      setLoginScript(finalScript)
      setPrivateLoginType(cachedData.privateLoginType || storedPrivateLogin.selectedType)
      setPrivateLoginMode(cachedData.privateLoginMode || storedPrivateLogin.selectedMode)
      setAutoLoginValues(cachedData.autoLoginValues || storedPrivateLogin.auto)
      setGoogleEmail(cachedData.googleEmail || storedGoogleCredentials.email)
      setGooglePassword(cachedData.googlePassword || storedGoogleCredentials.password)
      setEnableLogin(Boolean(cachedData.privateLoginEnabled && cachedData.privateLoginType === 'google'))
      setCropFigmaStatusBar(Boolean(cachedData.cropFigmaStatusBar))
      setFigmaStatusBarHeight(cachedData.figmaStatusBarHeight || '44')
      setCropFigmaBottomBar(Boolean(cachedData.cropFigmaBottomBar))
      setFigmaBottomBarHeight(cachedData.figmaBottomBarHeight || '34')
    }
  }, [cachedData, user?.id])

  useEffect(() => {
    const loadFormDefaults = async () => {
      try {
        const res = await axios.get<ComparisonFormDefaults>('/api/v1/comparison-form-defaults')
        setShowCropScreenshotControls(Boolean(res.data.show_crop_screenshot_controls))
        setShowCropFigmaStatusBarControl(Boolean(res.data.show_crop_figma_status_bar_control))
        setShowContinueWithGoogle(res.data.show_continue_with_google !== false)
        if (res.data.show_continue_with_google === false) {
          setPrivateLoginType('normal')
        }

        if (
          res.data.default_select_all_crop_controls
          && res.data.show_crop_screenshot_controls
          && res.data.show_crop_figma_status_bar_control
        ) {
          setCropFigmaStatusBar(true)
          setCropFigmaBottomBar(true)
          setStatusBarAuto(true)
          setBottomBarAuto(true)
          setExcludeTopSystemBar(false)
          setExcludeBottomSystemBar(false)
        }

        if (res.data.default_figma_source === 'link' || res.data.default_figma_source === 'upload') {
          setFigmaSource(res.data.default_figma_source)
        }
        if (res.data.default_implementation_target === 'website' || res.data.default_implementation_target === 'app') {
          setImplementationTarget(res.data.default_implementation_target)
        }
      } catch (err) {
        console.warn('Failed to load comparison form defaults:', err)
      }
    }

    void loadFormDefaults()
  }, [cachedData])

  useEffect(() => {
    if (appPlatform === 'ios' && appCaptureSource === 'system') {
      setAppCaptureSource('local')
    }
  }, [appPlatform, appCaptureSource])

  useEffect(() => {
    setAppCapturedImage(null)
    setAppDevices([])
    setSelectedAppDevice('')
    setLocalDaemonReady(false)
    setLocalDaemonDiagnostics(null)
    setSystemAndroidSession(null)
  }, [appPlatform, appCaptureSource])

  useEffect(() => {
    if (canUseAutoStatusBar) return
    setStatusBarAuto(false)
    setBottomBarAuto(false)
    setDetectedStatusBarHeight(null)
    setDetectedBottomBarHeight(null)
  }, [canUseAutoStatusBar])

  useEffect(() => {
    if (appCaptureSource === 'system') {
      setSystemAndroidSession(null)
      loadSystemImages()
    }
  }, [appCaptureSource, systemDevicePreset, customSystemWidth, customSystemHeight])

  useEffect(() => {
    if (showSystemDevicePopup) {
      loadSystemImages()
    }
  }, [showSystemDevicePopup])

  const fetchRealtimeCooldownStatus = useCallback(async (): Promise<void> => {
    if (figmaSource !== 'link') {
      setForceRefreshCooldownSeconds(0)
      return
    }

    const requestId = ++cooldownStatusRequestRef.current

    let tokenToCheck = figmaToken.trim() || cooldownTrackingToken.trim()
    if (hasOAuthToken && useOAuth) {
      try {
        const tokenResponse = await axios.get('/api/v1/oauth/token')
        const oauthToken = (tokenResponse.data?.access_token || '').trim()
        if (oauthToken) {
          tokenToCheck = oauthToken
        }
      } catch {
        // Ignore OAuth lookup failures and fall back to manual token if present.
      }
    }

    if (requestId !== cooldownStatusRequestRef.current) return

    if (!figmaUrl.trim() || !tokenToCheck) {
      setForceRefreshCooldownSeconds(0)
      return
    }

    try {
      const statusResponse = await axios.post('/api/v1/compare/cooldown-status', {
        figma_url: figmaUrl,
        access_token: tokenToCheck,
        node_id: figmaNodeId || null,
        force_refresh: forceRefresh,
      })

      if (requestId !== cooldownStatusRequestRef.current) return

      applyCooldownStatus(tokenToCheck, statusResponse.data)
    } catch {
      if (requestId !== cooldownStatusRequestRef.current) return
      const fallback = getTokenCooldownRemaining(tokenToCheck, figmaUrl, figmaNodeId, true)
      setForceRefreshCooldownSeconds(Math.max(fallback, 0))
    }
  }, [figmaSource, figmaToken, cooldownTrackingToken, hasOAuthToken, useOAuth, figmaUrl, figmaNodeId, forceRefresh, applyCooldownStatus])

  useEffect(() => {
    if (figmaSource !== 'link') {
      setForceRefreshCooldownSeconds(0)
      return
    }

    const timeout = window.setTimeout(() => {
      void fetchRealtimeCooldownStatus()
    }, 350)

    return () => {
      window.clearTimeout(timeout)
    }
  }, [figmaSource, figmaUrl, figmaNodeId, figmaToken, hasOAuthToken, useOAuth, forceRefresh, fetchRealtimeCooldownStatus])

  useEffect(() => {
    if (figmaSource !== 'link' || forceRefreshCooldownSeconds <= 0) return

    const interval = window.setInterval(() => {
      void fetchRealtimeCooldownStatus()
    }, 1000)

    return () => {
      window.clearInterval(interval)
    }
  }, [figmaSource, forceRefreshCooldownSeconds, fetchRealtimeCooldownStatus])

  useEffect(() => {
    const rawSuggestion = localStorage.getItem(COMPONENT_SELECTOR_SUGGESTION_KEY)
    if (!rawSuggestion) return
    localStorage.removeItem(COMPONENT_SELECTOR_SUGGESTION_KEY)

    let parsedSelector = ''
    let shouldAutoRetry = false

    try {
      const parsed = JSON.parse(rawSuggestion) as SelectorSuggestionPayload
      if (parsed && typeof parsed.selector === 'string') {
        parsedSelector = parsed.selector.trim()
        shouldAutoRetry = Boolean(parsed.autoRetry)
      }
    } catch {
      parsedSelector = rawSuggestion.trim()
      shouldAutoRetry = false
    }

    if (!parsedSelector) return

    setWebsiteSource('url')
    setScreenshotMode('component')
    setComponentSelector(parsedSelector)
    setAutoRetrySelector(parsedSelector)
    setAutoRetryPending(shouldAutoRetry)
    toast.info('Applied suggested component selector from previous error.')
  }, [])

  useEffect(() => {
    if (!autoRetryPending || loading) return
    if (websiteSource !== 'url') return

    const selected = autoRetrySelector.trim()
    if (!selected) return
    if (screenshotMode !== 'component') return
    if (componentSelector.trim() !== selected) return
    if (!websiteUrl.trim()) return

    setAutoRetryPending(false)
    toast.info('Retrying comparison with selected selector...')
    requestAnimationFrame(() => formRef.current?.requestSubmit())
  }, [
    autoRetryPending,
    autoRetrySelector,
    loading,
    websiteSource,
    screenshotMode,
    componentSelector,
    websiteUrl,
  ])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    let effectiveLoginScript = ''

    if (isComparisonLocked) {
      toast.error('Your free comparisons are finished. Please buy more comparisons to continue.')
      return
    }

    if (implementationTarget === 'website') {
      if (websiteSource === 'url') {
        if (!websiteUrl) {
          toast.error('Please fill in the website URL')
          return
        }
        if (screenshotMode === 'component' && !componentSelector.trim()) {
          toast.error('Please provide a component selector')
          return
        }
      } else {
        if (!uploadedWebsiteImage) {
          toast.error('Please upload a website screenshot before starting comparison')
          return
        }
      }
      if (enableLogin && websiteSource === 'url' && privateLoginType === 'normal') {
        if (privateLoginMode === 'auto') {
          const requiredValues = [
            autoLoginValues.username,
            autoLoginValues.password,
            autoLoginValues.usernameLocator,
            autoLoginValues.passwordLocator,
            autoLoginValues.submitLocator,
          ]
          if (requiredValues.some((value) => !value.trim())) {
            toast.error('Fill the target credentials and all three required login locators.')
            return
          }
          effectiveLoginScript = buildAutoLoginScript(autoLoginValues)
        } else {
          effectiveLoginScript = loginScript.trim()
          if (!effectiveLoginScript) {
            toast.error('Enter a login script before starting the comparison.')
            return
          }
        }
      } else if (enableLogin && websiteSource === 'url') {
        if (!googleProfile || googleProfile.status !== 'ready') {
          toast.error('Set up a ready Google session for this website before starting the comparison.')
          return
        }
      }
    } else {
      if (appInputMode === 'capture' && appCaptureLoading) {
        toast.error('Capturing in progress. Wait for the capture to finish.')
        return
      }
      if (appInputMode === 'capture' && !appCapturedImage) {
        toast.error('Capture an app screenshot before starting comparison')
        return
      }
      if (appInputMode === 'capture' && statusBarAuto && !detectedStatusBarHeight) {
        toast.error('The Android status bar height was not detected. Capture the screenshot again.')
        return
      }
      if (appInputMode === 'capture' && bottomBarAuto && !detectedBottomBarHeight) {
        toast.error('The Android bottom bar height was not detected. Capture the screenshot again.')
        return
      }
      if (appInputMode === 'upload' && !uploadedAppImage) {
        toast.error('Please upload an app screenshot before starting comparison')
        return
      }
    }

    if (figmaSource === 'link') {
      const needsToken = !hasOAuthToken || !useOAuth
      if (!figmaUrl || (needsToken && !figmaToken)) {
        toast.error('Please fill in Figma link and token information')
        return
      }

    } else {
      if (!uploadedImage) {
        toast.error('Please upload a design image before starting comparison')
        return
      }
    }

    setLoading(true)
    let requestFigmaToken = figmaToken.trim()

    try {
      let effectiveGoogleProfileId: string | null = null
      if (implementationTarget === 'website' && websiteSource === 'url' && enableLogin && privateLoginType === 'google') {
        const prepareResponse = await axios.post(`/api/v1/google-profiles/${googleProfile!.id}/prepare`, {
          target_url: websiteUrl,
          ...(googleEmail.trim() && googlePassword
            ? { credentials: { email: googleEmail.trim(), password: googlePassword } }
            : {}),
        })
        if (prepareResponse.data.action_required || !prepareResponse.data.ready) {
          toast.info(prepareResponse.data.message || 'The Google session needs attention. Continue setup to refresh it.')
          setGoogleSetupRequest((current) => current + 1)
          return
        }
        effectiveGoogleProfileId = googleProfile!.id
        if (user?.id) saveStoredGoogleCredentials(user.id, websiteUrl, googleEmail, googlePassword)
      }

      let figmaInput: any
      let activeFigmaToken = figmaToken.trim()

      if (figmaSource === 'link') {
        let accessToken = figmaToken
        if (hasOAuthToken && useOAuth) {
          try {
            const tokenResponse = await axios.get('/api/v1/oauth/token')
            accessToken = tokenResponse.data.access_token
            activeFigmaToken = (accessToken || '').trim()
            requestFigmaToken = activeFigmaToken
          } catch (err) {
            if (!figmaToken) {
              toast.error('OAuth token expired. Please reconnect or use a personal token.')
              setLoading(false)
              return
            }
          }
        }

        figmaInput = {
          type: 'url',
          value: figmaUrl,
          access_token: accessToken,
          ...(figmaNodeId && { node_id: figmaNodeId }),
        }

        const cooldownStatusResponse = await axios.post('/api/v1/compare/cooldown-status', {
          figma_url: figmaUrl,
          access_token: accessToken,
          node_id: figmaNodeId || null,
          force_refresh: forceRefresh,
        })

        const remaining = applyCooldownStatus(activeFigmaToken || accessToken || '', cooldownStatusResponse.data)
        const isBlocked = Boolean(cooldownStatusResponse.data?.blocked) && remaining > 0

        if (isBlocked) {
          const message =
            cooldownStatusResponse.data?.message ||
            `Figma request is rate-limited for this token. Try again in ${formatCooldown(remaining)}.`
          toast.error(message)
          return
        }
      } else {
        figmaInput = {
          type: 'file',
          value: uploadedImage?.relative_path || uploadedImage?.upload_path,
        }
      }

      let autoCroppedAppImage: UploadedAsset | null = null
      if (
        implementationTarget === 'app'
        && appInputMode === 'capture'
        && (statusBarAuto || bottomBarAuto)
      ) {
        autoCroppedAppImage = await createAutoCroppedAppImage()
      }

      let websiteInput: any
      if (implementationTarget === 'app') {
        const appImage = appInputMode === 'upload'
          ? uploadedAppImage
          : ((statusBarAuto || bottomBarAuto) ? autoCroppedAppImage : appCapturedImage)
        websiteInput = {
          type: 'file',
          value: appImage?.relative_path || appImage?.upload_path,
        }
      } else if (websiteSource === 'url') {
        websiteInput = {
          type: 'url',
          value: websiteUrl,
        }
      } else {
        websiteInput = {
          type: 'file',
          value: uploadedWebsiteImage?.relative_path || uploadedWebsiteImage?.upload_path,
        }
      }

      const selectedSystemPreset = SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)
      const activeViewport = implementationTarget === 'app' && appCaptureSource === 'system'
        ? {
          width: selectedSystemPreset?.width || Number(customSystemWidth) || 375,
          height: selectedSystemPreset?.height || Number(customSystemHeight) || 812,
        }
        : {
          width: parseInt(viewportWidth),
          height: parseInt(viewportHeight),
        }

      const response = await axios.post('/api/v1/compare', {
        figma_input: figmaInput,
        website_input: websiteInput,
        implementation_target: implementationTarget,
        implementation_source: implementationTarget === 'app'
          ? (appInputMode === 'upload' ? 'app_upload' : 'app_capture')
          : (websiteSource === 'upload' ? 'website_upload' : 'website_url'),
        options: {
          viewport: activeViewport,
          comparison_mode: comparisonMode,
          tolerance: {
            color: 5,
            spacing: 2,
            dimension: 2,
          },
          include_screenshots: true,
          generate_html_report: true,
          force_refresh: forceRefresh,
          app_normalization: implementationTarget === 'app' ? {
            platform: appPlatform,
            uploaded_figma_status_bar_height: activeUploadedFigmaStatusBarHeight,
            exclude_top_system_bar: appInputMode === 'upload' && excludeTopSystemBar,
            exclude_bottom_system_bar: appInputMode === 'upload' && excludeBottomSystemBar,
          } : null,
          figma_normalization: implementationTarget === 'app' && (cropFigmaStatusBar || cropFigmaBottomBar) ? {
            crop_status_bar: cropFigmaStatusBar,
            status_bar_height: activeFigmaStatusBarHeight,
            crop_bottom_bar: cropFigmaBottomBar,
            bottom_bar_height: activeFigmaBottomBarHeight,
          } : null,
          login_script: implementationTarget === 'website' && websiteSource === 'url' && enableLogin && privateLoginType === 'normal' ? effectiveLoginScript : null,
          google_profile_id: effectiveGoogleProfileId,
          screenshot_mode: implementationTarget === 'app' ? 'fullpage' : screenshotMode,
          component_selector: implementationTarget === 'website' && screenshotMode === 'component' ? componentSelector.trim() : null,
        },
      })

      trackEvent('comparison_start', {
        implementation_target: implementationTarget,
        implementation_source: implementationTarget === 'app'
          ? (appInputMode === 'upload' ? 'app_upload' : 'app_capture')
          : (websiteSource === 'upload' ? 'website_upload' : 'website_url'),
        reference_source: figmaSource === 'link' ? 'figma_link' : 'image_upload',
      })

      if (figmaSource === 'link') {
        const cooldownFromBackend = Number(response.data?.figma_token_cooldown_seconds || 0)
        if (cooldownFromBackend > 0) {
          const tokenForCooldown = activeFigmaToken || requestFigmaToken || figmaToken.trim()
          setCooldownTrackingToken(tokenForCooldown)
          setTokenCooldown(tokenForCooldown, figmaUrl, figmaNodeId, cooldownFromBackend)
          setForceRefreshCooldownSeconds(cooldownFromBackend)
        }
      }

      // Don't show success toast here - wait for actual completion in ReportDisplay
      const tokenToPersist = figmaToken.trim()
      if (tokenToPersist) {
        try {
          localStorage.setItem(LAST_FIGMA_TOKEN_KEY, tokenToPersist)
        } catch {
          // Ignore storage errors silently.
        }
      }
      try {
        localStorage.setItem(LAST_COMPONENT_SELECTOR_KEY, componentSelector.trim())
      } catch {
        // Ignore storage errors silently.
      }

      onComparisonStart(
        {
          jobId: response.data.job_id,
          status: response.data.status,
        },
        {
          figmaUrl,
          figmaToken,
          figmaNodeId,
          websiteUrl: implementationTarget === 'app' ? `${appPlatform} app screenshot` : websiteUrl,
          implementationTarget,
          implementationSource: implementationTarget === 'app'
            ? (appInputMode === 'upload' ? 'app_upload' : 'app_capture')
            : (websiteSource === 'upload' ? 'website_upload' : 'website_url'),
          viewportWidth: implementationTarget === 'app'
            ? String(
              appCaptureSource === 'system'
                ? (SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.width || Number(customSystemWidth) || 375)
                : viewportWidth
            )
            : viewportWidth,
          viewportHeight: implementationTarget === 'app'
            ? String(
              appCaptureSource === 'system'
                ? (SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.height || Number(customSystemHeight) || 812)
                : viewportHeight
            )
            : viewportHeight,
          comparisonMode,
          screenshotMode: implementationTarget === 'app' ? 'fullpage' : screenshotMode,
          componentSelector: implementationTarget === 'website' && screenshotMode === 'component' ? componentSelector.trim() : '',
          loginScript: implementationTarget === 'website' && websiteSource === 'url' && enableLogin && privateLoginType === 'normal' ? effectiveLoginScript : '',
          manualLoginScript: loginScript,
          privateLoginEnabled: implementationTarget === 'website' && websiteSource === 'url' && enableLogin,
          privateLoginType,
          privateLoginMode,
          autoLoginValues: { ...autoLoginValues },
          googleProfileId: effectiveGoogleProfileId || undefined,
          googleTargetOrigin: normalizeTargetOrigin(websiteUrl),
          googleEmail: privateLoginType === 'google' ? googleEmail.trim() : undefined,
          googlePassword: privateLoginType === 'google' ? googlePassword : undefined,
          uploadedFigmaStatusBarHeight,
          cropFigmaStatusBar,
          figmaStatusBarHeight,
          cropFigmaBottomBar,
          figmaBottomBarHeight,
        }
      )

      try {
        await refreshUser()
      } catch {
        // Ignore refresh errors here; comparison flow should continue.
      }
    } catch (error: any) {
      console.error('Error starting comparison:', error)
      const errorDetail = error?.response?.data?.detail

      if (error?.response?.status === 429 && figmaSource === 'link') {
        const cooldownData = parseCooldownFromError(errorDetail)
        if (cooldownData) {
          const tokenForCooldown = requestFigmaToken || figmaToken.trim()
          setCooldownTrackingToken(tokenForCooldown)
          setTokenCooldown(tokenForCooldown, figmaUrl, figmaNodeId, cooldownData.remaining)
          setForceRefreshCooldownSeconds(cooldownData.remaining)
          toast.error(cooldownData.message)
          return
        }
      }

      if (error?.response?.status === 403) {
        try {
          await refreshUser()
        } catch {
          // Ignore refresh errors after failed comparison start.
        }
      }
      toast.error(getErrorMessage(errorDetail))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="mx-auto max-w-4xl min-[1380px]:max-w-[1200px]">
      {/* Hero Section */}
      {/* <div className="text-center mb-8"> */}
        {/* <h1 className="text-3xl md:text-4xl font-bold text-gray-900 mb-3">
          Compare Your <span className="relative inline-block bg-gradient-to-r from-cyan-200 via-violet-100 to-fuchsia-200 bg-clip-text text-transparent drop-shadow-[0_1px_12px_rgba(103,232,249,0.55)] after:absolute after:-bottom-0.5 after:left-0 after:h-0.5 after:w-full after:rounded-full after:bg-gradient-to-r after:from-cyan-200 after:via-white after:to-fuchsia-200 after:shadow-[0_0_16px_rgba(217,70,239,0.7)]">Design</span> to Reality
        </h1> */}
        {/* <span className="text-gray-600 max-w-2xl mx-auto">
          Instantly detect visual inconsistencies between your Figma designs and live website implementation
        </span> */}
      {/* </div> */}

      {/* Main Form Card */}
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 overflow-hidden">
        {/* Card Header */}
        <div className="bg-gradient-to-r from-primary-600 via-primary-700 to-purple-700 px-6 py-5">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-white/20 rounded-lg backdrop-blur-sm">
                <Zap className="w-5 h-5 text-white" />
              </div>
              <div>
                <div className="flex items-center gap-2">
                  {/* <h2 className="text-xl font-semibold text-white">New Comparison</h2> */}
                  <h2 className="text-xl md:text-xl font-bold text-white">
          Compare Your <span className="relative inline-block bg-gradient-to-r from-cyan-200 via-violet-100 to-fuchsia-200 bg-clip-text text-transparent drop-shadow-[0_1px_12px_rgba(103,232,249,0.55)] after:absolute after:-bottom-0.5 after:left-0 after:h-0.5 after:w-full after:rounded-full after:bg-gradient-to-r after:from-cyan-200 after:via-white after:to-fuchsia-200 after:shadow-[0_0_16px_rgba(217,70,239,0.7)]">Design</span> to Reality
        </h2>
                  {user && !isComparisonLocked && (
                    <div className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 bg-emerald-50 border border-emerald-200 rounded-lg">
                      <span className="text-xs text-emerald-700 font-semibold">
                        {isFreePlanUser ? 'Free left:' : 'Left:'} {remainingComparisons}
                      </span>
                    </div>
                  )}
                </div>
                {/* <p className="text-primary-100 text-sm">Enter your design and website details</p> */}
                <p className="text-primary-100 text-sm">
          Instantly detect visual inconsistencies between your Figma designs and live website implementation
        </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              {cachedData && (
                <div className="hidden sm:inline-flex items-center gap-2 px-2.5 py-1.5 bg-white/15 border border-white/30 rounded-lg">
                  <Sparkles className="w-3.5 h-3.5 text-blue-100" />
                  <span className="text-xs font-medium text-blue-50 whitespace-nowrap">Previous inputs restored</span>
                </div>
              )}
              {onShowHistory && (
                <button
                  type="button"
                  onClick={onShowHistory}
                  className="flex items-center gap-2 px-4 py-2 bg-white/10 hover:bg-white/20 text-white rounded-lg transition-all border border-white/20"
                >
                  <Clock className="w-4 h-4" />
                  <span className="font-medium">History</span>
                </button>
              )}
            </div>
          </div>
        </div>

        <div className="p-6 md:p-8">
          {cachedData && (
            <div className="mb-3 flex justify-start sm:hidden">
              <div className="inline-flex items-center gap-2 px-3 py-1.5 bg-blue-50 border border-blue-200 rounded-lg">
                <Sparkles className="w-3.5 h-3.5 text-blue-600" />
                <span className="text-xs font-medium text-blue-700">Previous inputs restored</span>
              </div>
            </div>
          )}

          {user && user.role !== 'admin' && isComparisonLocked && (
            <div className="mb-6 px-4 py-3 rounded-xl border bg-rose-50 border-rose-200">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-rose-700">
                    {isFreePlanUser ? 'Free Comparison Usage' : 'Comparison Usage'}
                  </p>
                  <p className="text-xs text-rose-600">
                    Used {comparisonUsed} of {comparisonLimit} comparisons.
                  </p>
                </div>
                <div className="text-sm font-semibold text-rose-700">
                  {isFreePlanUser ? 'Free comparisons left' : 'Comparisons left'}: {remainingComparisons}
                </div>
              </div>
              <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-xs text-rose-600">
                  You have used all your free comparisons. Buy more comparisons to continue.
                </p>
                <button
                  type="button"
                  onClick={redirectToPricing}
                  className="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-semibold transition-colors"
                >
                  Buy Comparisons
                </button>
              </div>
            </div>
          )}

          <form ref={formRef} onSubmit={handleSubmit} className="space-y-8">
            <div className="relative grid grid-cols-1 gap-8 min-[1380px]:grid-cols-2 min-[1380px]:gap-4">
              <div className="pointer-events-none absolute left-1/2 top-0 z-10 hidden -translate-x-1/2 -translate-y-1/2 flex-col items-center min-[1380px]:flex">
                <p className="inline-flex items-center gap-2 rounded-full border border-slate-200/90 bg-gradient-to-r from-purple-50 via-white to-emerald-50 px-3 py-1 text-[11px] font-bold uppercase  text-slate-700 shadow-[0_10px_24px_-18px_rgba(15,23,42,0.8)] backdrop-blur  sm:text-sm">
                  COMPARE WITH
                </p>
              </div>

              {/* Divider */}
              <div className="relative order-2 min-[1380px]:hidden">
                <div className="flex items-center gap-2 sm:gap-3">
                  <div className="h-px flex-1 bg-gradient-to-r from-purple-200/90 to-slate-200/80"></div>
                  <span className="inline-flex items-center gap-2 rounded-full border border-slate-200/90 bg-gradient-to-r from-purple-50 via-white to-emerald-50 px-3 py-1 text-[11px] font-bold uppercase tracking-[0.16em] text-slate-700 shadow-[0_8px_20px_-16px_rgba(15,23,42,0.8)] sm:text-xs">
                    <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-gradient-to-r from-primary-500/15 to-emerald-500/15">
                      <GitCompareArrows className="h-3 w-3 text-primary-600" />
                    </span>
                    COMPARE WITH
                  </span>
                  <div className="h-px flex-1 bg-gradient-to-r from-slate-200/80 to-emerald-200/90"></div>
                </div>
              </div>

              {/* Figma Input Section */}
              <div className="order-1 space-y-4 min-[1380px]:rounded-2xl min-[1380px]:border min-[1380px]:border-purple-100 min-[1380px]:bg-gradient-to-b min-[1380px]:from-white min-[1380px]:to-purple-50/30 min-[1380px]:p-6 min-[1380px]:shadow-sm min-[1380px]:shadow-purple-100/50">
                <div className="flex items-center gap-3 mb-4 min-[1380px]:mb-5">
                  <div className="p-2.5 bg-gradient-to-br from-purple-500 to-pink-500 rounded-xl shadow-lg shadow-purple-200">
                    <Figma className="w-5 h-5 text-white" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-gray-900">Figma Design</h3>
                  </div>
                </div>

                <div className="mb-4 grid grid-cols-2 gap-1 rounded-xl border border-fuchsia-100 bg-fuchsia-50/70 p-1 text-sm min-[1380px]:mb-5">
                  <button
                    type="button"
                    onClick={() => setFigmaSource('link')}
                    className={`flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 font-semibold transition-all ${figmaSource === 'link' ? 'bg-gradient-to-r from-fuchsia-500 to-pink-500 text-white shadow-sm shadow-fuchsia-200' : 'text-gray-600 hover:bg-white'}`}
                  >
                    <KeyRound className="h-4 w-4" />
                    Token & Link
                  </button>

                  <button
                    type="button"
                    onClick={() => setFigmaSource('upload')}
                    className={`flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 font-semibold transition-all ${figmaSource === 'upload' ? 'bg-gradient-to-r from-fuchsia-500 to-pink-500 text-white shadow-sm shadow-fuchsia-200' : 'text-gray-600 hover:bg-white'}`}
                  >
                    <Upload className="h-4 w-4" />
                    Upload
                  </button>
                </div>

                {figmaSource === 'link' ? (
                  <>
                    <div className="mb-1 p-4 bg-gradient-to-r from-gray-50 to-slate-50 rounded-xl border border-gray-200">
                      <FigmaOAuth onTokenChange={setHasOAuthToken} />
                    </div>

                    <label className="text-sm font-medium text-gray-600 mb-2 block flex items-center gap-2">
                      <span>Figma Token</span>
                    </label>
                    {/* Token input */}
                    {hasOAuthToken ? (
                      <div className="space-y-3 pl-4 border-l-2 border-gray-200">
                        <label className="flex items-center gap-3 cursor-pointer group">
                          <div className="relative">
                            <input
                              type="checkbox"
                              id="useOAuth"
                              checked={useOAuth}
                              onChange={(e) => setUseOAuth(e.target.checked)}
                              className="sr-only peer"
                            />
                            <div className="w-10 h-6 bg-gray-200 rounded-full peer-checked:bg-primary-600 transition-colors"></div>
                            <div className="absolute left-1 top-1 w-4 h-4 bg-white rounded-full shadow peer-checked:translate-x-4 transition-transform"></div>
                          </div>
                          <span className="text-sm text-gray-700 group-hover:text-gray-900">
                            Use OAuth token <span className="text-green-600 font-medium">(Connected ✓)</span>
                          </span>
                        </label>
                        {!useOAuth && (
                          <input
                            type="text"
                            value={figmaToken}
                            onChange={(e) => setFigmaToken(e.target.value)}
                            placeholder="Figma API Token (personal token)"
                            className="w-full px-4 py-3 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-primary-500 focus:bg-white focus:ring-4 focus:ring-primary-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                            required
                          />
                        )}
                      </div>
                    ) : (
                      <div className="pl-4 border-l-2 border-gray-200">
                        <input
                          type="text"
                          value={figmaToken}
                          onChange={(e) => setFigmaToken(e.target.value)}
                          placeholder="Figma API Token"
                          className="w-full px-4 py-3 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-primary-500 focus:bg-white focus:ring-4 focus:ring-primary-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                          required
                        />
                        <p className="text-xs text-gray-500 mt-2">
                          Get your token from{' '}
                          <a
                            href="https://www.figma.com/developers/api#access-tokens"
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-primary-600 hover:text-primary-700 font-medium hover:underline"
                          >
                            Figma Developers
                          </a>
                          {' '}or connect with OAuth above.
                        </p>
                      </div>
                    )}

                    <div className="relative mt-3">
                      <p className="text-xs text-gray-800 mt-2 flex items-start gap-1.5 relative mb-2">
                        <span>Paste your Figma file or frame URL</span>
                      </p>
                      <input
                        type="url"
                        value={figmaUrl}
                        onChange={(e) => setFigmaUrl(e.target.value)}
                        placeholder="https://www.figma.com/design/ABC123/Design-Name?node-id=123-456"
                        className="w-full px-4 py-3.5 bg-gray-50 border-2 placeholder:text-xs border-gray-200 rounded-xl focus:border-primary-500 focus:bg-white focus:ring-4 focus:ring-primary-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                        required
                      />
                    </div>

                    <div className="pl-4 border-l-2 border-gray-200">
                      <label className="text-sm font-medium text-gray-600 mb-2 block flex items-center gap-2">
                        <span>Frame/Node ID</span>
                        <span className="px-2 py-0.5 bg-amber-100 text-amber-700 text-xs rounded-full">Auto-extracted from URL if provided</span>
                      </label>
                      <input
                        type="text"
                        value={figmaNodeId}
                        onChange={(e) => setFigmaNodeId(e.target.value)}
                        placeholder="e.g., 4614-49797 (auto-extracted from URL)"
                        className="w-full px-4 py-3 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-primary-500 focus:bg-white focus:ring-4 focus:ring-primary-100 transition-all outline-none text-gray-900 placeholder-gray-400 text-sm"
                      />
                      <p className="text-xs text-gray-500 mt-2 flex items-start gap-1.5">
                        <span className="text-amber-500">💡</span>
                        <span>Specify a node ID to compare only that frame if didnot auto-extracted.</span>
                      </p>
                    </div>

                    {forceRefreshCooldownSeconds > 0 && (
                      <div className="pl-4">
                        <div className="flex items-center gap-2">
                          <p className="text-xs text-rose-700 font-medium">
                            Next uncached fetch allowed in {formatCooldown(forceRefreshCooldownSeconds)}
                          </p>
                          <div className="relative group inline-flex items-center">
                            <Info className="w-3.5 h-3.5 text-rose-500 cursor-help" />
                            <div className="pointer-events-none absolute left-1/2 top-full z-10 mt-2 w-64 -translate-x-1/2 rounded-md bg-gray-900 px-2.5 py-2 text-[11px] leading-snug text-white opacity-0 shadow-lg transition-opacity group-hover:opacity-100">
                              Cached results for the same token, file, and node can be reused instantly. New comparisons or force refresh requests must wait {cooldownWindowSeconds} seconds between runs for the same token.
                            </div>
                          </div>
                        </div>
                        <p className="text-xs text-rose-600 mt-1">
                          Same token is temporarily blocked for new Figma fetches. Cached comparisons still work.
                        </p>
                      </div>
                    )}
                  </>
                ) : (
                  <div className="space-y-4">
                    <div className="h-44 rounded-xl border-2 border-dashed border-primary-980 bg-primary-940 flex flex-col items-center justify-center gap-3 px-6 py-4 text-center">
                      {uploadedImage ? (
                        <div className="flex w-full items-center justify-between gap-3 text-left">
                          <button
                            type="button"
                            onClick={() => setShowUploadedFigmaPreview(true)}
                            className="flex min-w-0 flex-1 items-center justify-between gap-3 rounded-xl border border-fuchsia-200 bg-white p-3 shadow-sm transition hover:scale-[1.01] hover:shadow-md"
                          >
                            <div className="min-w-0">
                              <div className="truncate text-sm font-semibold text-gray-800">{uploadedImage.filename}</div>
                              <div className="text-xs text-gray-600">{uploadedImage.file_type}</div>
                            </div>
                            <img
                              src={getUploadedAssetUrl(uploadedImage)}
                              alt="Uploaded Figma design preview"
                              className="h-12 w-16 shrink-0 rounded-lg border border-fuchsia-100 bg-white object-cover object-top shadow-sm"
                            />
                          </button>
                          <button
                            type="button"
                            onClick={clearUploadedImage}
                            className="shrink-0 px-3 py-2 text-xs font-medium bg-red-100 text-red-700 rounded-lg"
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => fileInputRef.current?.click()}
                            className="px-5 py-2 text-sm font-semibold text-gray-800 bg-white border border-purple-200 rounded-lg shadow-sm hover:bg-purple-100 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed"
                            disabled={uploadingImage}
                          >
                            {uploadingImage ? 'Uploading...' : 'Click to upload'}
                          </button>
                          <p className="text-sm font-medium text-gray-700">or drag and drop</p>
                          <p className="text-xs text-gray-600">PNG / JPG / JPEG (max 50MB)</p>
                        </>
                      )}
                      <input
                        ref={fileInputRef}
                        type="file"
                        accept="image/png,image/jpeg,image/jpg,image/svg+xml"
                        className="hidden"
                        onChange={handleImageUpload}
                      />
                    </div>

                    {!uploadedImage && (
                      <div className="rounded-xl border border-gray-200 bg-gray-50 p-3">
                        <p className="text-xs font-medium text-gray-700">Figma upload instructions:</p>
                        <ol className="mt-1 space-y-1 pl-4 text-xs text-gray-500 list-decimal">
                          <li>Open your frame in Figma and zoom to the exact area you want to compare.</li>
                          <li>Export the frame as PNG from the right sidebar (Export section).</li>
                          <li>Save it on your computer, then upload that file here.</li>
                        </ol>
                      </div>
                    )}

                    {figmaUploadHistory.length > 0 && (
                      <div className="rounded-2xl border border-fuchsia-100 bg-white p-3 shadow-sm">
                        <div className="mb-3 flex items-center justify-between gap-3">
                          <div>
                            <p className="text-sm font-bold text-gray-900">Recent Figma uploads</p>
                            <p className="text-xs text-gray-500">Select from your last 10 unique uploads.</p>
                          </div>
                          <span className="rounded-full bg-fuchsia-50 px-2.5 py-1 text-[11px] font-semibold text-fuchsia-700">
                            {figmaUploadHistory.length}/10
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
                          {figmaUploadHistory.map((asset) => {
                            const isSelected = uploadedImage && getFigmaUploadHistoryKey(uploadedImage) === getFigmaUploadHistoryKey(asset)
                            return (
                              <button
                                key={getFigmaUploadHistoryKey(asset)}
                                type="button"
                                onClick={() => handleFigmaHistorySelect(asset)}
                                className={`group overflow-hidden rounded-xl border bg-white text-left shadow-sm transition hover:-translate-y-0.5 hover:border-fuchsia-300 hover:shadow-md ${isSelected ? 'border-fuchsia-500 ring-2 ring-fuchsia-100' : 'border-gray-200'}`}
                              >
                                <div className="relative h-20 bg-gray-50">
                                  <img
                                    src={getUploadedAssetUrl(asset)}
                                    alt={asset.filename}
                                    className="h-full w-full object-cover object-top transition group-hover:scale-105"
                                  />
                                  {isSelected && (
                                    <span className="absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-full bg-fuchsia-600 text-white shadow-sm">
                                      <CheckCircle2 className="h-4 w-4" />
                                    </span>
                                  )}
                                </div>
                                <div className="p-2">
                                  <p className="truncate text-xs font-semibold text-gray-900">{asset.filename}</p>
                                  <p className="truncate text-[11px] text-gray-500">{asset.file_type || 'image'}</p>
                                </div>
                              </button>
                            )
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {showCropFigmaStatusBarControl && implementationTarget === 'app' && (figmaSource === 'link' || Boolean(uploadedImage)) && (
                  <div className="rounded-xl border border-fuchsia-100 bg-fuchsia-50/70 p-2.5">
                    <div className="mb-2 flex items-center justify-between gap-2">
                      <p className="text-sm font-bold text-gray-900">Crop Figma bars</p>
                      <p className="text-[11px] font-medium text-fuchsia-700">App only</p>
                    </div>
                    <div className="flex items-center gap-3 rounded-lg border border-fuchsia-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-fuchsia-200">
                      <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={cropFigmaStatusBar}
                          onChange={(e) => setCropFigmaStatusBar(e.target.checked)}
                          className="h-4 w-4 shrink-0 rounded border-gray-300 text-fuchsia-700 focus:ring-fuchsia-500"
                        />
                        <span className="text-sm font-semibold text-gray-900">Crop status bar from Figma</span>
                      </label>
                      {cropFigmaStatusBar && (
                        <div className="flex w-28 shrink-0 items-center gap-2 rounded-lg border-2 border-gray-200 bg-white px-2.5 py-1.5 focus-within:border-fuchsia-500">
                          <input
                            type="number"
                            min="0"
                            max="200"
                            value={figmaStatusBarHeight}
                            onChange={(e) => setFigmaStatusBarHeight(e.target.value)}
                            className="min-w-0 flex-1 bg-transparent text-sm font-semibold text-gray-800 outline-none"
                          />
                          <span className="shrink-0 text-xs font-semibold text-gray-500">px</span>
                        </div>
                      )}
                    </div>
                    <div className="mt-2 flex items-center gap-3 rounded-lg border border-fuchsia-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-fuchsia-200">
                      <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                        <input
                          type="checkbox"
                          checked={cropFigmaBottomBar}
                          onChange={(e) => setCropFigmaBottomBar(e.target.checked)}
                          className="h-4 w-4 shrink-0 rounded border-gray-300 text-fuchsia-700 focus:ring-fuchsia-500"
                        />
                        <span className="text-sm font-semibold text-gray-900">Crop bottom bar from Figma</span>
                      </label>
                      {cropFigmaBottomBar && (
                        <div className="flex w-28 shrink-0 items-center gap-2 rounded-lg border-2 border-gray-200 bg-white px-2.5 py-1.5 focus-within:border-fuchsia-500">
                          <input
                            type="number"
                            min="0"
                            max="200"
                            value={figmaBottomBarHeight}
                            onChange={(e) => setFigmaBottomBarHeight(e.target.value)}
                            className="min-w-0 flex-1 bg-transparent text-sm font-semibold text-gray-800 outline-none"
                          />
                          <span className="shrink-0 text-xs font-semibold text-gray-500">px</span>
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>

              {/* Implementation Input Section */}
              <div className="order-3 space-y-4 min-[1380px]:rounded-2xl min-[1380px]:border min-[1380px]:border-emerald-100 min-[1380px]:bg-gradient-to-b min-[1380px]:from-white min-[1380px]:to-emerald-50/30 min-[1380px]:p-6 min-[1380px]:shadow-sm min-[1380px]:shadow-emerald-100/50">
                <div className="flex items-center gap-3 mb-4 min-[1380px]:mb-5">
                  <div className="p-2.5 bg-gradient-to-br from-emerald-500 to-teal-500 rounded-xl shadow-lg shadow-emerald-200">
                    {implementationTarget === 'website' ? <Globe className="w-5 h-5 text-white" /> : <Smartphone className="w-5 h-5 text-white" />}
                  </div>
                  <div>
                    <h3 className="font-semibold text-gray-900">Implementation</h3>
                    <p className="text-xs text-gray-500">Choose Website or App for the actual screenshot</p>
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2 rounded-xl border border-emerald-100 bg-emerald-50/60 p-1">
                  <button
                    type="button"
                    onClick={() => setImplementationTarget('website')}
                    className={`flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold transition-all ${implementationTarget === 'website' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-600 hover:bg-white'}`}
                  >
                    <Globe className="h-4 w-4" />
                    Website
                  </button>
                  <button
                    type="button"
                    onClick={() => setImplementationTarget('app')}
                    className={`flex items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-semibold transition-all ${implementationTarget === 'app' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-600 hover:bg-white'}`}
                  >
                    <Smartphone className="h-4 w-4" />
                    App
                  </button>
                </div>

                {implementationTarget === 'website' ? (
                  <>
                <div className="mb-4 inline-grid grid-cols-2 gap-1 rounded-full border border-emerald-100 bg-white p-1 text-sm shadow-sm shadow-emerald-100/60 min-[1380px]:mb-5">
                  <button
                    type="button"
                    onClick={() => setWebsiteSource('url')}
                    className={`flex items-center justify-center gap-2 rounded-full px-4 py-2 font-semibold transition-all ${websiteSource === 'url' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-500 hover:bg-emerald-50 hover:text-emerald-700'}`}
                  >
                    <Globe className="h-4 w-4" />
                    Url
                  </button>

                  <button
                    type="button"
                    onClick={() => setWebsiteSource('upload')}
                    className={`flex items-center justify-center gap-2 rounded-full px-4 py-2 font-semibold transition-all ${websiteSource === 'upload' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-500 hover:bg-emerald-50 hover:text-emerald-700'}`}
                  >
                    <Upload className="h-4 w-4" />
                    Upload
                  </button>
                </div>

                {websiteSource === 'url' ? (
                  <>
                    <div className="relative">
                      <p className="text-xs text-gray-800 mt-2 flex items-start gap-1.5 relative mb-2">
                        <span>Enter the live website to compare against</span>
                      </p>
                      <input
                        type="url"
                        list="website-url-history"
                        value={websiteUrl}
                        onChange={(e) => setWebsiteUrl(e.target.value)}
                        placeholder="https://example.com"
                        className="w-full px-4 py-3.5 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                        required
                      />
                      {websiteUrlHistory.length > 0 && (
                        <datalist id="website-url-history">
                          {websiteUrlHistory.map((url) => (
                            <option key={url} value={url} />
                          ))}
                        </datalist>
                      )}
                    </div>

                    {/* Viewport */}
                  <div className="grid grid-cols-2 gap-4">
                      <div>
                        <label className="text-sm font-medium text-gray-700 mb-2 block">
                          Viewport Width
                        </label>
                        <input
                          type="number"
                          value={viewportWidth}
                          onChange={(e) => setViewportWidth(e.target.value)}
                          className="w-full px-4 py-2.5 bg-gray-50 border-2 border-gray-200 rounded-lg focus:border-primary-500 focus:bg-white transition-all outline-none"
                          min="320"
                          max="3840"
                        />
                      </div>
                      <div>
                        <label className="text-sm font-medium text-gray-700 mb-2 block">
                          Viewport Height
                        </label>
                        <input
                          type="number"
                          value={viewportHeight}
                          onChange={(e) => setViewportHeight(e.target.value)}
                          className="w-full px-4 py-2.5 bg-gray-50 border-2 border-gray-200 rounded-lg focus:border-primary-500 focus:bg-white transition-all outline-none"
                          min="240"
                          max="2160"
                        />
                      </div>
                    </div>


                    {/* Capture Settings */}
                    <div className="overflow-hidden rounded-2xl border-2 border-emerald-100 bg-emerald-50/30">
                      <div className="space-y-3 p-3">
                        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                          <div className="flex items-center gap-2.5">
                            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-emerald-100 text-emerald-700">
                              <Camera size={16} />
                            </div>
                            <div>
                              <p className="text-sm font-semibold text-gray-800">Screenshot mode</p>
                              <p className="text-[11px] text-gray-500">Choose capture mode</p>
                            </div>
                          </div>
                          <div className="grid grid-cols-2 rounded-xl border border-emerald-100 bg-white p-1 shadow-sm">
                            <button type="button" aria-pressed={screenshotMode === 'fullpage'} onClick={() => setScreenshotMode('fullpage')} className={`flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${screenshotMode === 'fullpage' ? 'bg-emerald-600 text-white shadow-sm' : 'text-gray-600 hover:bg-emerald-50'}`}>
                              <Monitor size={13} /> Full page
                            </button>
                            <button type="button" aria-pressed={screenshotMode === 'component'} onClick={() => setScreenshotMode('component')} className={`flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${screenshotMode === 'component' ? 'bg-emerald-600 text-white shadow-sm' : 'text-gray-600 hover:bg-emerald-50'}`}>
                              <Ruler size={13} /> Component
                            </button>
                          </div>
                        </div>

                        {screenshotMode === 'component' && (
                          <div className="rounded-xl border border-emerald-100 bg-white p-2.5">
                            <textarea
                              value={componentSelector}
                              onChange={(e) => setComponentSelector(e.target.value)}
                              placeholder="#hero-section, main, [aria-label='Content']"
                              rows={2}
                              className="w-full rounded-lg border-2 border-gray-200 bg-gray-50 px-3 py-2 font-mono text-xs text-gray-900 outline-none transition placeholder:text-gray-400 focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100"
                              required
                            />
                            <p className="mt-1.5 text-[11px] text-gray-500">Enter an ID, class, element, or aria-label selector.</p>
                          </div>
                        )}
                      </div>

                      <div className="border-t border-emerald-100 bg-white/70">
                        <label className="group flex cursor-pointer items-center justify-between gap-3 p-3 transition hover:bg-emerald-50/70">
                          <div className="flex items-center gap-2.5">
                            <div className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg transition ${enableLogin ? 'bg-emerald-100 text-emerald-700' : 'bg-gray-100 text-gray-500'}`}>
                              <KeyRound size={16} />
                            </div>
                            <div>
                              <p className="text-sm font-semibold text-gray-800">Private page login</p>
                              <p className="text-[11px] text-gray-500">Authenticate before capturing protected pages</p>
                            </div>
                          </div>
                          <div className="relative shrink-0">
                            <input type="checkbox" checked={enableLogin} onChange={(e) => setEnableLogin(e.target.checked)} className="peer sr-only" />
                            <div className="h-6 w-11 rounded-full bg-gray-200 transition peer-checked:bg-emerald-500 peer-focus-visible:ring-4 peer-focus-visible:ring-emerald-100"></div>
                            <div className="absolute left-1 top-1 h-4 w-4 rounded-full bg-white shadow transition-transform peer-checked:translate-x-5"></div>
                          </div>
                        </label>

                        {enableLogin && (
                          <div className="border-t border-emerald-100 p-3">
                            <PrivateLoginConfiguration
                              websiteUrl={websiteUrl}
                              userId={user?.id}
                              loginType={privateLoginType}
                              onLoginTypeChange={setPrivateLoginType}
                              showGoogleLogin={showContinueWithGoogle}
                              mode={privateLoginMode}
                              onModeChange={setPrivateLoginMode}
                              script={loginScript}
                              onScriptChange={setLoginScript}
                              autoValues={autoLoginValues}
                              onAutoValuesChange={setAutoLoginValues}
                              googleEmail={googleEmail}
                              googlePassword={googlePassword}
                              googleProfile={googleProfile}
                              googleSetupRequest={googleSetupRequest}
                              onGoogleEmailChange={setGoogleEmail}
                              onGooglePasswordChange={setGooglePassword}
                              onGoogleProfileChange={setGoogleProfile}
                            />
                          </div>
                        )}
                      </div>
                    </div>

                    
                  </>
                ) : (
                  <div className="space-y-4">
                    <div className="h-44 rounded-xl border-2 border-dashed border-emerald-300 bg-emerald-50 flex flex-col items-center justify-center gap-3 px-6 py-4 text-center">
                      {uploadedWebsiteImage ? (
                        <div className="flex w-full items-center justify-between gap-3 text-left">
                          <button
                            type="button"
                            onClick={() => setShowUploadedWebsitePreview(true)}
                            className="flex min-w-0 flex-1 items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-white p-3 shadow-sm transition hover:scale-[1.01] hover:shadow-md"
                          >
                            <div className="min-w-0">
                              <div className="truncate text-sm font-semibold text-gray-800">{uploadedWebsiteImage.filename}</div>
                              <div className="text-xs text-gray-600">{uploadedWebsiteImage.file_type}</div>
                            </div>
                            <img
                              src={getUploadedAssetUrl(uploadedWebsiteImage)}
                              alt="Uploaded website screenshot preview"
                              className="h-12 w-16 shrink-0 rounded-lg border border-emerald-100 bg-white object-cover object-top shadow-sm"
                            />
                          </button>
                          <button
                            type="button"
                            onClick={clearUploadedWebsiteImage}
                            className="shrink-0 px-3 py-2 text-xs font-medium bg-red-100 text-red-700 rounded-lg"
                          >
                            Remove
                          </button>
                        </div>
                      ) : (
                        <>
                          <button
                            type="button"
                            onClick={() => websiteFileInputRef.current?.click()}
                            className="px-5 py-2 text-sm font-semibold text-gray-800 bg-white border border-emerald-200 rounded-lg shadow-sm hover:bg-emerald-100 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed"
                            disabled={uploadingWebsiteImage}
                          >
                            {uploadingWebsiteImage ? 'Uploading...' : 'Click to upload'}
                          </button>
                          <p className="text-sm font-medium text-gray-700">or drag and drop</p>
                          <p className="text-xs text-gray-600">PNG / JPG / JPEG (max 50MB)</p>
                        </>
                      )}
                      <input
                        ref={websiteFileInputRef}
                        type="file"
                        accept="image/png,image/jpeg,image/jpg,image/svg+xml"
                        className="hidden"
                        onChange={handleWebsiteImageUpload}
                      />
                    </div>

                    {!uploadedWebsiteImage && (
                    <div className="rounded-xl border border-gray-200 bg-gray-50 p-3">
                      <p className="text-xs font-medium text-gray-700">Website upload instructions:</p>
                      <ol className="mt-1 space-y-1 pl-4 text-xs text-gray-500 list-decimal">
                        <li>Open the website in your browser and right-click, then choose Inspect.</li>
                        <li>Use the element picker icon to select the target element on the page.</li>
                        <li>In Elements panel, open the selected node menu (three dots) and choose Capture node screenshot.</li>
                        <li>Save it to your computer, then upload it here.</li>
                      </ol>
                    </div>
                    )}
                  </div>
                )}
                  </>
                ) : (
                    <div className="space-y-5">
                    <div>
                      <div className="inline-grid grid-cols-2 gap-1 rounded-full border border-emerald-100 bg-white p-1 shadow-sm shadow-emerald-100/60">
                        <button
                          type="button"
                          onClick={() => setAppInputMode('capture')}
                          className={`flex items-center justify-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition-all ${appInputMode === 'capture' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-500 hover:bg-emerald-50 hover:text-emerald-700'}`}
                        >
                          <Camera className="h-4 w-4" />
                          Capture
                        </button>
                        <button
                          type="button"
                          onClick={() => setAppInputMode('upload')}
                          className={`flex items-center justify-center gap-2 rounded-full px-4 py-2 text-sm font-semibold transition-all ${appInputMode === 'upload' ? 'bg-emerald-700 text-white shadow-sm' : 'text-gray-500 hover:bg-emerald-50 hover:text-emerald-700'}`}
                        >
                          <Upload className="h-4 w-4" />
                          Upload
                        </button>
                      </div>
                    </div>

                    {appInputMode === 'capture' ? (
                      <>
                    <div className="relative grid grid-cols-2 gap-2 rounded-2xl border border-gray-200 bg-white p-2 pt-3 shadow-sm shadow-gray-100">
                      <span className="absolute -top-2 left-1/4 -translate-x-1/2 rounded-full border border-gray-200 bg-white px-2 text-[11px] font-semibold text-gray-600 shadow-sm">Platform</span>
                      <span className="absolute -top-2 left-3/4 -translate-x-1/2 rounded-full border border-gray-200 bg-white px-2 text-[11px] font-semibold text-gray-600 shadow-sm">Source</span>
                      <div className="rounded-xl bg-gray-50 px-2 py-1.5">
                        <div className="grid grid-cols-2 gap-1">
                          {(['android', 'ios'] as AppPlatform[]).map((platform) => (
                            <button
                              key={platform}
                              type="button"
                              onClick={() => setAppPlatform(platform)}
                              className={`flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-semibold capitalize transition-all ${appPlatform === platform ? 'bg-white text-emerald-800 shadow-sm ring-1 ring-emerald-200' : 'text-gray-500 hover:bg-white hover:text-emerald-700'}`}
                            >
                              {platform === 'android' ? (
                                <svg viewBox="0 0 24 24" className="h-3.5 w-3.5" fill="currentColor" aria-hidden="true">
                                  <path d="M7.2 8.3h9.6a.9.9 0 0 1 .9.9v7.2a.9.9 0 0 1-.9.9h-.7v2.1a.8.8 0 0 1-1.6 0v-2.1h-5v2.1a.8.8 0 0 1-1.6 0v-2.1h-.7a.9.9 0 0 1-.9-.9V9.2a.9.9 0 0 1 .9-.9Zm-2.7 1.2a.8.8 0 0 1 .8.8v4.5a.8.8 0 0 1-1.6 0v-4.5a.8.8 0 0 1 .8-.8Zm15 0a.8.8 0 0 1 .8.8v4.5a.8.8 0 0 1-1.6 0v-4.5a.8.8 0 0 1 .8-.8ZM8.3 6.9 6.9 4.5a.5.5 0 1 1 .9-.5l1.5 2.5a7.3 7.3 0 0 1 5.4 0L16.2 4a.5.5 0 1 1 .9.5l-1.4 2.4H8.3Zm1.5 3.6a.7.7 0 1 0 0 1.4.7.7 0 0 0 0-1.4Zm4.4 0a.7.7 0 1 0 0 1.4.7.7 0 0 0 0-1.4Z" />
                                </svg>
                              ) : (
                                <Apple className="h-3.5 w-3.5" />
                              )}
                              {platform}
                            </button>
                          ))}
                        </div>
                      </div>

                      <div className="rounded-xl bg-gray-50 px-2 py-1.5">
                        <div className="grid grid-cols-1 gap-1">
                          <button
                            type="button"
                            onClick={() => setAppCaptureSource('local')}
                            className={`flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-semibold transition-all ${appCaptureSource === 'local' ? 'bg-white text-emerald-800 shadow-sm ring-1 ring-emerald-200' : 'text-gray-500 hover:bg-white hover:text-emerald-700'}`}
                          >
                            <Monitor className="h-3.5 w-3.5" />
                            Local
                          </button>
                          {/* System source is kept for the app/systemEmu branch and future restore.
                          <button
                            type="button"
                            onClick={() => appPlatform === 'android' && setAppCaptureSource('system')}
                            disabled={appPlatform === 'ios'}
                            className={`flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-xs font-semibold transition-all disabled:cursor-not-allowed disabled:opacity-45 ${appCaptureSource === 'system' ? 'bg-white text-emerald-800 shadow-sm ring-1 ring-emerald-200' : 'text-gray-500 hover:bg-white hover:text-emerald-700'}`}
                          >
                            <Server className="h-3.5 w-3.5" />
                            System
                          </button>
                          */}
                        </div>
                      </div>
                    </div>

                    {isSystemAppCaptureSource ? (
                      <div className="rounded-xl border border-emerald-100 bg-emerald-50 p-4">
                        <label className="text-sm font-medium text-gray-700 mb-2 block">System Android Device</label>
                        <div className="grid grid-cols-5 gap-2">
                          {SYSTEM_ANDROID_PRESETS.map((preset) => (
                            <button
                              key={preset.id}
                              type="button"
                              onClick={() => setSystemDevicePreset(preset.id)}
                              className={`rounded-lg border px-3 py-2 text-xs font-semibold ${systemDevicePreset === preset.id ? 'border-emerald-600 bg-white text-emerald-700 shadow-sm' : 'border-emerald-100 bg-emerald-50 text-gray-600 hover:bg-white'}`}
                            >
                              {preset.width} x {preset.height}
                            </button>
                          ))}
                          <button
                            type="button"
                            onClick={() => setSystemDevicePreset('custom')}
                            className={`rounded-lg border px-3 py-2 text-xs font-semibold ${systemDevicePreset === 'custom' ? 'border-emerald-600 bg-white text-emerald-700 shadow-sm' : 'border-emerald-100 bg-emerald-50 text-gray-600 hover:bg-white'}`}
                          >
                            Custom
                          </button>
                        </div>
                        {systemDevicePreset === 'custom' && (
                          <div className="mt-3 grid grid-cols-2 gap-3">
                            <input
                              type="number"
                              value={customSystemWidth}
                              onChange={(e) => setCustomSystemWidth(e.target.value)}
                              placeholder="Custom width"
                              className="w-full rounded-lg border-2 border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500"
                            />
                            <input
                              type="number"
                              value={customSystemHeight}
                              onChange={(e) => setCustomSystemHeight(e.target.value)}
                              placeholder="Custom height"
                              className="w-full rounded-lg border-2 border-gray-200 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-500"
                            />
                          </div>
                        )}
                      </div>
                    ) : (
                      <div className="space-y-3 rounded-xl border border-gray-200 bg-gray-50 p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2 text-xs text-gray-500">
                            {localDaemonReady && (
                              <span className="rounded-full border border-emerald-200 bg-emerald-100 px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide text-emerald-700">
                                Connected
                              </span>
                            )}
                            <span>{localDaemonReady ? 'Local devices ready' : 'Connect Android Studio, USB phones, or iOS simulators.'}</span>
                          </div>
                          <button
                            type="button"
                            onClick={checkLocalDaemon}
                            disabled={appActionLoading}
                            className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-white px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                          >
                            <RefreshCw className="h-3.5 w-3.5" />
                            {localDaemonReady ? 'Reconnect' : 'Connect'}
                          </button>
                        </div>

                        {localDaemonUrl && (
                          <div className="rounded-lg border border-gray-200 bg-white px-3 py-2 text-[11px] text-gray-600 sm:flex sm:items-start sm:justify-between sm:gap-4">
                            <div className="min-w-0">
                              <div className="font-semibold text-gray-700">Helper: {localDaemonUrl}</div>
                              {localDaemonDiagnostics?.adb?.command && (
                                <div className="mt-1 break-all">ADB: {localDaemonDiagnostics.adb.command}</div>
                              )}
                            </div>
                            {localDaemonReady && appPlatform === 'android' && (
                              <div className="mt-2 shrink-0 space-y-1 border-t border-gray-100 pt-2 font-semibold text-gray-700 sm:mt-0 sm:border-l sm:border-t-0 sm:pl-4 sm:pt-0">
                                <div>Status bar: {selectedAppDeviceDetails?.statusBarHeight ? `${selectedAppDeviceDetails.statusBarHeight} px` : 'Not detected'}</div>
                                <div>Bottom bar: {selectedAppDeviceDetails?.bottomBarHeight ? `${selectedAppDeviceDetails.bottomBarHeight} px` : 'Not detected'}</div>
                              </div>
                            )}
                            {localDaemonDiagnostics?.adb?.devicesOutput && !appDevices.length && (
                              <pre className="mt-2 max-h-24 overflow-auto whitespace-pre-wrap rounded bg-gray-50 p-2 font-mono text-[10px] text-gray-600">{localDaemonDiagnostics.adb.devicesOutput}</pre>
                            )}
                          </div>
                        )}

                        <div className="flex items-center gap-2">
                          <label className="shrink-0 text-sm font-medium text-gray-700">Device</label>
                          <div className="flex min-w-0 flex-1 items-center gap-2 rounded-xl border-2 border-gray-200 bg-white px-3 py-2 focus-within:border-emerald-500">
                            <Smartphone className="h-4 w-4 shrink-0 text-emerald-600" />
                            <select
                              value={selectedAppDevice}
                              onChange={(e) => setSelectedAppDevice(e.target.value)}
                              className="min-w-0 flex-1 bg-transparent text-sm font-medium text-gray-800 outline-none"
                            >
                              {appDevices.map((device) => <option key={device.id} value={device.id}>{device.name || device.id}{device.width && device.height ? ` - ${device.width} x ${device.height}` : ''}{device.density ? ` - ${Number(device.density).toFixed(2)}x` : ''}{device.state ? ` - ${device.state}` : ''}</option>)}
                              {appDevices.length === 0 && <option value="">No device loaded</option>}
                            </select>
                            <span className="hidden shrink-0 rounded-full bg-gray-50 px-2 py-1 text-[11px] font-semibold text-gray-600 sm:inline-flex">
                              {(() => {
                                const device = appDevices.find((item) => item.id === selectedAppDevice)
                                const density = Number(device?.density || 0)
                                const size = device?.width && device?.height ? `${device.width} x ${device.height}` : appPlatform.toUpperCase()
                                return density > 0 ? `${size} @ ${density.toFixed(2)}x` : size
                              })()}
                            </span>
                            <button
                              type="button"
                              onClick={() => loadAppDevices(appCaptureSource)}
                              disabled={appActionLoading}
                              className="rounded-full p-1 text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                              title="Refresh devices"
                            >
                              <RefreshCw className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        </div>
                      </div>
                    )}

                    {isLocalAppCaptureSource && !localDaemonReady && (
                      <div className="rounded-2xl border border-blue-100 bg-blue-50/40 p-3 shadow-sm shadow-blue-100/60">
                        <div className="mb-2 flex items-start gap-2">
                          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-blue-600 text-white shadow-sm shadow-blue-100">
                            <Info className="h-4 w-4" />
                          </div>
                          <div>
                            <p className="text-sm font-bold text-gray-900">Connect Local Helper</p>
                            <p className="text-xs text-gray-600">Install the daemon, then click Connect above.</p>
                          </div>
                        </div>

                        <div className="space-y-2 text-xs">
                          {[
                            ['Clone repo', 'git clone https://github.com/ashfaqahmed39/local-daemon.git'],
                            ['Open folder', 'cd local-daemon'],
                            ['Install packages', 'npm install'],
                          ].map(([label, command]) => (
                            <div key={command} className="flex items-center gap-2 rounded-xl border border-gray-200 bg-white px-2 py-1.5 shadow-sm">
                              <span className="w-24 shrink-0 font-semibold text-gray-600">{label}</span>
                              <code className="min-w-0 flex-1 break-all rounded-lg bg-gray-100 px-2 py-1 font-mono text-[11px] text-gray-700">{command}</code>
                              <button
                                type="button"
                                onClick={() => copyCommand(command)}
                                className="inline-flex shrink-0 items-center justify-center rounded-lg border border-gray-200 bg-white p-1.5 text-gray-700 hover:bg-gray-100"
                                title="Copy command"
                              >
                                <Copy className="h-3 w-3" />
                              </button>
                            </div>
                          ))}

                          <div className="grid gap-2 md:grid-cols-3">
                            {[
                              ['macOS', 'npm run helper:install:macos'],
                              ['Linux', 'npm run helper:install:linux'],
                              ['Windows', 'npm run helper:install:windows'],
                            ].map(([label, command]) => (
                              <div key={label} className="min-w-0 rounded-xl border border-gray-200 bg-white p-2 shadow-sm">
                                <div className="mb-1 flex items-center justify-between gap-2">
                                  <p className="font-semibold text-gray-700">{label}</p>
                                  <button
                                    type="button"
                                    onClick={() => copyCommand(command)}
                                    className="inline-flex shrink-0 items-center justify-center rounded-lg border border-gray-200 bg-white p-1.5 text-gray-700 hover:bg-gray-100"
                                    title="Copy command"
                                  >
                                    <Copy className="h-3 w-3" />
                                  </button>
                                </div>
                                <code className="block break-all rounded-lg bg-gray-100 px-2 py-1.5 font-mono text-[11px] leading-4 text-gray-700">{command}</code>
                              </div>
                            ))}
                          </div>

                          <p className="rounded-xl bg-gray-200 px-3 py-2 text-[11px] font-medium text-gray-700">After installation completes, return here and click Connect.</p>
                        </div>
                      </div>
                    )}

                    <input
                      ref={appBuildInputRef}
                      type="file"
                      accept={appPlatform === 'android' ? '.apk' : '.zip,.app'}
                      className="hidden"
                      onChange={(e) => setAppBuildFile(e.target.files?.[0] || null)}
                    />

                    {isLocalAppCaptureSource && localDaemonReady && (
                      <>
                        <div className="relative space-y-3 rounded-2xl border border-gray-200 bg-white p-3 pt-3 shadow-sm shadow-gray-100">
                          <span className="absolute -top-2 left-1/2 -translate-x-1/2 rounded-full border border-gray-200 bg-white px-3 text-xs font-semibold text-gray-700 shadow-sm">Navigation</span>
                          <div className="grid grid-cols-2 gap-1 rounded-xl border border-gray-200 bg-gray-50 p-1">
                            <button
                              type="button"
                              onClick={() => setAppNavigationMode('manual')}
                              className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${appNavigationMode === 'manual' ? 'bg-white text-emerald-800 shadow-sm ring-1 ring-emerald-200' : 'text-gray-500 hover:bg-white hover:text-emerald-700'}`}
                            >
                              Manual Navigation
                            </button>
                            <button
                              type="button"
                              onClick={() => setAppNavigationMode('assisted')}
                              className={`rounded-lg px-3 py-2 text-xs font-semibold transition-all ${appNavigationMode === 'assisted' ? 'bg-white text-emerald-800 shadow-sm ring-1 ring-emerald-200' : 'text-gray-500 hover:bg-white hover:text-emerald-700'}`}
                            >
                              Assisted Setup
                            </button>
                          </div>

                          {appNavigationMode === 'manual' ? (
                            <div className="space-y-3">
                              <div className="flex items-start gap-2 rounded-xl border border-blue-100 bg-blue-50 px-3 py-2.5 text-xs leading-5 text-blue-800">
                                <Info className="mt-0.5 h-4 w-4 shrink-0" />
                                <span>Open the app manually and navigate to the screen you want to compare, then capture a screenshot with the buttons below.</span>
                              </div>
                              <div className="grid grid-cols-2 gap-3">
                                <button
                                  type="button"
                                  onClick={captureAppScreenshot}
                                  disabled={appActionLoading || !selectedAppDevice}
                                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                                >
                                  <Camera className="h-4 w-4" />
                                  Capture Screenshot
                                </button>
                                <button
                                  type="button"
                                  onClick={captureAppScrollScreenshot}
                                  disabled={appActionLoading || !selectedAppDevice}
                                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-60"
                                >
                                  <ChevronDown className="h-4 w-4" />
                                  {appScrollCaptureLoading ? 'Capturing full page...' : 'Scroll Screenshot'}
                                </button>
                              </div>
                            </div>
                          ) : (
                            <>
                              <div className="grid grid-cols-2 gap-2">
                                  <button
                                    type="button"
                                    onClick={() => setAppSource('upload')}
                                    className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-left transition-all ${appSource === 'upload' ? 'border-emerald-500 bg-emerald-50 text-emerald-800 shadow-sm shadow-emerald-100 ring-1 ring-emerald-100' : 'border-gray-200 bg-white text-gray-700 hover:border-emerald-200 hover:bg-emerald-50'}`}
                                  >
                                    <Upload className="h-4 w-4 shrink-0" />
                                    <span>
                                      <span className="block text-sm font-bold leading-tight">Upload Build</span>
                                      <span className={`block text-[11px] leading-tight ${appSource === 'upload' ? 'text-emerald-700' : 'text-gray-500'}`}>Install APK or app</span>
                                    </span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setAppSource('installed')}
                                    className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-left transition-all ${appSource === 'installed' ? 'border-emerald-500 bg-emerald-50 text-emerald-800 shadow-sm shadow-emerald-100 ring-1 ring-emerald-100' : 'border-gray-200 bg-white text-gray-700 hover:border-emerald-200 hover:bg-emerald-50'}`}
                                  >
                                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                                    <span>
                                      <span className="block text-sm font-bold leading-tight">Already Installed</span>
                                      <span className={`block text-[11px] leading-tight ${appSource === 'installed' ? 'text-emerald-700' : 'text-gray-500'}`}>Use an app on device</span>
                                    </span>
                                  </button>
                              </div>

                              {appSource === 'upload' && (
                                <div className="rounded-xl border-2 border-dashed border-emerald-300 bg-emerald-50 p-4 text-center">
                                  <button
                                    type="button"
                                    onClick={() => appBuildInputRef.current?.click()}
                                    className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-white px-4 py-2 text-sm font-semibold text-gray-800 hover:bg-emerald-100"
                                  >
                                    Choose {appPlatform === 'android' ? 'APK' : 'Simulator .app ZIP'}
                                  </button>
                                  <p className="mt-2 text-xs text-gray-600">{appBuildFile ? appBuildFile.name : 'No build selected'}</p>
                                  <button
                                    type="button"
                                    onClick={installAppBuild}
                                    disabled={appActionLoading || !appBuildFile || !selectedAppDevice}
                                    className="mt-3 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                                  >
                                    Install Build
                                  </button>
                                </div>
                              )}

                              <div>
                                <label className="text-sm font-medium text-gray-700 mb-2 block">
                                  {appPlatform === 'android' ? 'Package Name' : 'Bundle ID'} {appSource === 'upload' ? <span className="px-2 py-0.5 bg-amber-100 text-amber-700 text-xs rounded-full">auto-filled after install when detectable</span> : ''}
                                </label>
                                <input
                                  type="text"
                                  list="app-identifier-history"
                                  value={appIdentifier}
                                  onChange={(e) => setAppIdentifier(e.target.value)}
                                  placeholder={appPlatform === 'android' ? 'com.example.app' : 'com.example.app'}
                                  className="w-full rounded-xl border-2 border-gray-200 bg-gray-50 px-4 py-3 text-sm outline-none transition-all focus:border-emerald-500 focus:bg-white"
                                />
                                {appIdentifierHistory.length > 0 && (
                                  <datalist id="app-identifier-history">
                                    {appIdentifierHistory.map((identifier) => (
                                      <option key={identifier} value={identifier} />
                                    ))}
                                  </datalist>
                                )}
                              </div>

                              <div className="space-y-3">
                                <button
                                  type="button"
                                  onClick={launchApp}
                                  disabled={appActionLoading || !selectedAppDevice}
                                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-emerald-200 bg-white px-4 py-3 text-sm font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                                >
                                  <Play className="h-4 w-4" />
                                  Launch App
                                </button>
                                <div className="grid grid-cols-2 gap-3">
                                  <button
                                    type="button"
                                    onClick={captureAppScreenshot}
                                    disabled={appActionLoading || !selectedAppDevice}
                                    className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                                  >
                                    <Camera className="h-4 w-4" />
                                    Capture Screenshot
                                  </button>
                                  <button
                                    type="button"
                                    onClick={captureAppScrollScreenshot}
                                    disabled={appActionLoading || !selectedAppDevice}
                                    className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-800 hover:bg-emerald-100 disabled:opacity-60"
                                  >
                                    <ChevronDown className="h-4 w-4" />
                                    {appScrollCaptureLoading ? 'Capturing full page...' : 'Scroll Screenshot'}
                                  </button>
                                </div>
                              </div>
                            </>
                          )}
                          {appScrollCaptureLoading && (
                            <>
                              <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs leading-5 text-amber-800">
                                <Info className="mt-0.5 h-4 w-4 shrink-0" />
                                <span><span className="font-semibold">Hang on tight.</span> Scroll capture may take some time. Thanks for your patience.</span>
                              </div>
                              <div className="flex items-start gap-2 rounded-xl border border-gray-200 bg-gray-50 px-3 py-2.5 text-xs leading-5 text-gray-700">
                                <Info className="mt-0.5 h-4 w-4 shrink-0" />
                                <span>Scroll capture starts from the current position and scrolls down. Navigate to where you want the capture to start before clicking Scroll Screenshot.</span>
                              </div>
                            </>
                          )}
                          {showCropScreenshotControls && appCapturedImage && getUploadedAssetUrl(appCapturedImage) && (
                            <button
                              type="button"
                              onClick={() => setShowAppScreenshotPreview(true)}
                              className="flex w-full items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-left shadow-sm transition hover:scale-[1.01] hover:shadow-md"
                            >
                              <div className="min-w-0">
                                <p className="truncate text-sm font-semibold text-gray-800">Captured Screenshot preview: {appCapturedImage.filename}</p>
                              </div>
                              <img
                                src={getUploadedAssetUrl(appCapturedImage)}
                                alt="Captured app screenshot preview"
                                className="h-12 w-10 shrink-0 rounded-lg border border-emerald-200 bg-white object-cover object-top shadow-sm"
                              />
                            </button>
                          )}
                        </div>
                      </>
                    )}

                    {isSystemAppCaptureSource && (
                      <div className="rounded-xl border border-amber-100 bg-amber-50 p-3 text-xs text-amber-800">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <span>
                            {systemAndroidSession
                              ? `System Android session ready on ${systemAndroidSession.device_id}. Navigate in the popup, then capture from here.`
                              : 'Open the popup to start Live emulator.'}
                          </span>
                          <button
                            type="button"
                            onClick={() => setShowSystemDevicePopup(true)}
                            className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
                          >
                            Open Device Popup
                          </button>
                        </div>
                      </div>
                    )}

                    {showSystemDevicePopup && (
                      <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-2">
                        <div className="max-h-[98vh] w-full max-w-6xl overflow-hidden rounded-2xl bg-white shadow-2xl">
                          <div className="grid max-h-[98vh] gap-4 overflow-auto p-3 lg:grid-cols-[minmax(0,1fr)_340px]">
                            <div className="min-h-[700px]">
                              {systemAndroidSession?.stream_url && systemAndroidSession.status === 'ready' ? (
                                <iframe
                                  title="System Android Device"
                                  src={systemAndroidSession.stream_url}
                                  className="h-[calc(98vh-24px)] min-h-[700px] w-full rounded-xl border border-gray-200 bg-black"
                                />
                              ) : (
                                <div className="flex h-full min-h-[700px] flex-col items-center justify-center rounded-xl border border-dashed border-gray-300 bg-gradient-to-b from-gray-50 to-white px-6 text-center">
                                  <div className="mb-4 flex h-16 w-16 items-center justify-center rounded-2xl bg-emerald-50 ring-1 ring-emerald-100">
                                    <Smartphone className="h-9 w-9 text-emerald-600" />
                                  </div>
                                  <p className="text-sm font-semibold text-gray-800">
                                    {systemAndroidSession ? `System device status: ${systemAndroidSession.status}` : 'Start the system device'}
                                  </p>
                                  <p className={`mt-2 max-w-md text-xs leading-5 ${systemAndroidSession?.status === 'failed' ? 'text-red-600' : 'text-gray-500'}`}>
                                    {systemAndroidSession
                                      ? (systemAndroidSession.last_error || `Backend session ${systemAndroidSession.id} is connected to ${systemAndroidSession.device_id}. Live navigation appears when the session is ready and the stream is exposed.`)
                                      : 'Start Device will ask the backend to boot or reuse an Android emulator for this preset.'}
                                  </p>
                                  <div className="mt-4 rounded-full bg-white px-3 py-1 text-xs font-semibold text-gray-600 shadow-sm ring-1 ring-gray-200">
                                    {systemAndroidSession
                                      ? `Active device: ${systemAndroidSession.width} x ${systemAndroidSession.height}`
                                      : `Selected device: ${SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.width || customSystemWidth} x ${SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.height || customSystemHeight}`}
                                  </div>
                                </div>
                              )}
                            </div>

                            <div className="space-y-3 rounded-xl border border-emerald-100 bg-emerald-50/50 p-4">
                              <div className="flex items-start justify-between gap-3">
                                <div>
                                  <p className="font-semibold text-gray-900">System Android Device</p>
                                  <p className="text-xs text-gray-500">
                                    Preset: {SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.width || customSystemWidth} x {SYSTEM_ANDROID_PRESETS.find((preset) => preset.id === systemDevicePreset)?.height || customSystemHeight}
                                  </p>
                                </div>
                                <button
                                  type="button"
                                  onClick={() => setShowSystemDevicePopup(false)}
                                  className="rounded-lg px-3 py-1 text-sm font-semibold text-gray-500 hover:bg-white"
                                >
                                  Close
                                </button>
                              </div>

                              <div className="rounded-xl border border-emerald-100 bg-white p-3">
                                <div className="flex items-start justify-between gap-3">
                                  <div>
                                    <p className="text-sm font-semibold text-gray-800">Device Image</p>
                                    <p className="mt-1 text-xs text-gray-500">
                                      {selectedSystemImage
                                        ? `${selectedSystemImage.width} x ${selectedSystemImage.height} - ${selectedSystemImage.status}`
                                        : 'Image status not loaded'}
                                    </p>
                                  </div>
                                  <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold uppercase tracking-wide ${isSelectedSystemImageInstalled ? 'bg-emerald-100 text-emerald-700' : selectedSystemImage?.status === 'installing' ? 'bg-amber-100 text-amber-700' : 'bg-gray-100 text-gray-600'}`}>
                                    {isSelectedSystemImageInstalled ? 'Installed' : selectedSystemImage?.status || 'Unknown'}
                                  </span>
                                </div>
                                {selectedSystemImage?.error && <p className="mt-2 text-xs text-red-600">{selectedSystemImage.error}</p>}
                                <button
                                  type="button"
                                  onClick={installSystemDeviceImage}
                                  disabled={systemImageLoading || selectedSystemImage?.status === 'installing' || isSelectedSystemImageInstalled}
                                  className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg border border-emerald-200 bg-white px-3 py-2 text-xs font-semibold text-emerald-700 hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
                                >
                                  {selectedSystemImage?.status === 'installing' ? 'Installing Device Image...' : 'Install Device Image'}
                                </button>
                              </div>

                              <button
                                type="button"
                                onClick={startSystemDevice}
                                disabled={appActionLoading || !isSelectedSystemImageInstalled}
                                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                              >
                                <Smartphone className="h-4 w-4" />
                                {systemAndroidSession ? 'Restart Device Session' : 'Start Device'}
                              </button>

                              <div>
                                <label className="mb-2 block text-sm font-medium text-gray-700">App Source</label>
                                <div className="grid grid-cols-2 gap-3">
                                  <button
                                    type="button"
                                    onClick={() => setAppSource('upload')}
                                    className={`flex items-center gap-2 rounded-2xl border p-3 text-left transition-all ${appSource === 'upload' ? 'border-emerald-500 bg-emerald-50 text-emerald-800 shadow-sm shadow-emerald-100 ring-1 ring-emerald-100' : 'border-gray-200 bg-white text-gray-700 hover:border-emerald-200 hover:bg-white'}`}
                                  >
                                    <Upload className="h-5 w-5 shrink-0" />
                                    <span className="text-sm font-bold">Upload Build</span>
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => setAppSource('installed')}
                                    className={`flex items-center gap-2 rounded-2xl border p-3 text-left transition-all ${appSource === 'installed' ? 'border-emerald-500 bg-emerald-50 text-emerald-800 shadow-sm shadow-emerald-100 ring-1 ring-emerald-100' : 'border-gray-200 bg-white text-gray-700 hover:border-emerald-200 hover:bg-white'}`}
                                  >
                                    <CheckCircle2 className="h-5 w-5 shrink-0" />
                                    <span className="text-sm font-bold">Already Installed</span>
                                  </button>
                                </div>
                              </div>

                              {appSource === 'upload' && (
                                <div className="rounded-xl border-2 border-dashed border-emerald-300 bg-white p-4 text-center">
                                  <button
                                    type="button"
                                    onClick={() => appBuildInputRef.current?.click()}
                                    className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-white px-4 py-2 text-sm font-semibold text-gray-800 hover:bg-emerald-100"
                                  >
                                    Choose APK
                                  </button>
                                  <p className="mt-2 line-clamp-2 break-all text-xs text-gray-600">{appBuildFile ? appBuildFile.name : 'No build selected'}</p>
                                  <button
                                    type="button"
                                    onClick={installAppBuild}
                                    disabled={appActionLoading || !appBuildFile || !isSystemSessionReady}
                                    className="mt-3 rounded-lg bg-emerald-700 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                                  >
                                    Install Build
                                  </button>
                                </div>
                              )}

                              <div>
                                <label className="mb-2 block text-sm font-medium text-gray-700">Package Name {appSource === 'upload' ? <span className="px-2 py-0.5 bg-amber-100 text-amber-700 text-xxs rounded-full">auto-filled after install when detectable</span> : ''}</label>
                                <input
                                  type="text"
                                  list="app-identifier-history"
                                  value={appIdentifier}
                                  onChange={(e) => setAppIdentifier(e.target.value)}
                                  placeholder="com.example.app"
                                  className="w-full rounded-xl border-2 border-gray-200 bg-white px-4 py-3 text-sm outline-none transition-all focus:border-emerald-500"
                                />
                              </div>

                              <button
                                type="button"
                                onClick={launchApp}
                                disabled={appActionLoading || !isSystemSessionReady}
                                className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-emerald-200 bg-white px-4 py-3 text-sm font-semibold text-emerald-700 hover:bg-emerald-50 disabled:opacity-60"
                              >
                                <Play className="h-4 w-4" />
                                Launch App
                              </button>

                              <button
                                type="button"
                                onClick={captureAppScreenshot}
                                disabled={appActionLoading || !isSystemSessionReady}
                                className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-700 px-4 py-3 text-sm font-semibold text-white hover:bg-emerald-800 disabled:opacity-60"
                              >
                                <Camera className="h-4 w-4" />
                                Capture Screenshot
                              </button>

                              {appCapturedImage && getUploadedAssetUrl(appCapturedImage) && (
                                <button
                                  type="button"
                                  onClick={() => setShowAppScreenshotPreview(true)}
                                  className="overflow-hidden rounded-xl border border-emerald-200 bg-white text-left shadow-sm"
                                >
                                  <img
                                    src={getUploadedAssetUrl(appCapturedImage)}
                                    alt="Captured app screenshot preview"
                                    className="h-40 w-full object-cover object-top"
                                  />
                                  <div className="p-2 text-xs font-semibold text-gray-700">Open captured screenshot</div>
                                </button>
                              )}
                            </div>
                          </div>
                        </div>
                      </div>
                    )}

                    {!showCropScreenshotControls && appCapturedImage && getUploadedAssetUrl(appCapturedImage) && (
                      <button
                        type="button"
                        onClick={() => setShowAppScreenshotPreview(true)}
                        className="flex w-full items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-left shadow-sm transition hover:scale-[1.01] hover:shadow-md"
                      >
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-gray-800">Captured Screenshot preview: {appCapturedImage.filename}</p>
                        </div>
                        <img
                          src={getUploadedAssetUrl(appCapturedImage)}
                          alt="Captured app screenshot preview"
                          className="h-12 w-10 shrink-0 rounded-lg border border-emerald-200 bg-white object-cover object-top shadow-sm"
                        />
                      </button>
                    )}

                    {showCropScreenshotControls && appCapturedImage && getUploadedAssetUrl(appCapturedImage) && (
                      <div className="rounded-xl border border-emerald-100 bg-emerald-50/70 p-2.5">
                        <div className="mb-2 flex items-center justify-between gap-2">
                          <p className="text-sm font-bold text-gray-900">Crop from screenshot</p>
                          <p className="text-[11px] font-medium text-emerald-700">After Start</p>
                        </div>
                        <div className="grid gap-1.5 sm:grid-cols-2">
                          {/* Manual capture crop controls are intentionally hidden. */}
                          {canUseAutoStatusBar && (
                            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-emerald-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-emerald-200">
                              <input
                                type="checkbox"
                                checked={statusBarAuto}
                                onChange={(e) => {
                                  setStatusBarAuto(e.target.checked)
                                  if (e.target.checked) setExcludeTopSystemBar(false)
                                }}
                                className="h-4 w-4 rounded border-gray-300 text-emerald-700 focus:ring-emerald-500"
                              />
                              <span className="text-sm font-semibold text-gray-900">Status bar auto</span>
                            </label>
                          )}
                          {canUseAutoStatusBar && (
                            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-emerald-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-emerald-200">
                              <input
                                type="checkbox"
                                checked={bottomBarAuto}
                                onChange={(e) => {
                                  setBottomBarAuto(e.target.checked)
                                  if (e.target.checked) setExcludeBottomSystemBar(false)
                                }}
                                className="h-4 w-4 rounded border-gray-300 text-emerald-700 focus:ring-emerald-500"
                              />
                              <span className="text-sm font-semibold text-gray-900">Bottom bar auto</span>
                            </label>
                          )}
                        </div>
                      </div>
                    )}

                    {showAppScreenshotPreview && appCapturedImage && getUploadedAssetUrl(appCapturedImage) && (
                      <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
                        <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
                          <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
                            <div className="min-w-0">
                              <p className="truncate font-semibold text-gray-900">{appCapturedImage.filename}</p>
                              <p className="text-xs text-gray-500">Captured app screenshot</p>
                            </div>
                            <div className="flex items-center gap-2">
                              <a
                                href={getUploadedAssetUrl(appCapturedImage)}
                                download={appCapturedImage.filename || 'app-screenshot.png'}
                                className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-sm font-semibold text-emerald-700 hover:bg-emerald-100"
                              >
                                <Download className="h-4 w-4" />
                                Download
                              </a>
                              <button
                                type="button"
                                onClick={() => setShowAppScreenshotPreview(false)}
                                className="rounded-lg px-3 py-1.5 text-sm font-semibold text-gray-600 hover:bg-gray-100"
                              >
                                Close
                              </button>
                            </div>
                          </div>
                          <div className="overflow-auto bg-slate-100 p-4">
                            <img
                              src={getUploadedAssetUrl(appCapturedImage)}
                              alt="Captured app screenshot full preview"
                              className="mx-auto max-h-[78vh] max-w-full rounded-xl bg-white object-contain shadow-lg"
                            />
                          </div>
                        </div>
                      </div>
                    )}

                      </>
                    ) : (
                      <div className="space-y-4">
                        <div className="h-44 rounded-xl border-2 border-dashed border-emerald-300 bg-emerald-50 flex flex-col items-center justify-center gap-3 px-6 py-4 text-center">
                          {uploadedAppImage ? (
                            <div className="flex w-full items-center justify-center gap-3 text-left">
                              <button
                                type="button"
                                onClick={() => setShowUploadedAppPreview(true)}
                                className="flex min-w-0 max-w-md flex-1 items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-white p-3 shadow-sm transition hover:scale-[1.01] hover:shadow-md"
                              >
                                <div className="min-w-0 text-center sm:text-left">
                                  <div className="truncate text-sm font-semibold text-gray-800">{uploadedAppImage.filename}</div>
                                  <div className="text-xs text-gray-600">{uploadedAppImage.file_type}</div>
                                </div>
                                <img
                                  src={getUploadedAssetUrl(uploadedAppImage)}
                                  alt="Uploaded app screenshot preview"
                                  className="h-12 w-16 shrink-0 rounded-lg border border-emerald-100 bg-white object-cover object-top shadow-sm"
                                />
                              </button>
                              <button
                                type="button"
                                onClick={clearUploadedAppImage}
                                className="shrink-0 px-3 py-2 text-xs font-medium bg-red-100 text-red-700 rounded-lg"
                              >
                                Remove
                              </button>
                            </div>
                          ) : (
                            <>
                              <button
                                type="button"
                                onClick={() => appUploadInputRef.current?.click()}
                                className="px-5 py-2 text-sm font-semibold text-gray-800 bg-white border border-emerald-200 rounded-lg shadow-sm hover:bg-emerald-100 transition-all duration-200 disabled:opacity-50 disabled:cursor-not-allowed"
                                disabled={uploadingAppImage}
                              >
                                {uploadingAppImage ? 'Uploading...' : 'Click to upload'}
                              </button>
                              <p className="text-sm font-medium text-gray-700">or drag and drop</p>
                              <p className="text-xs text-gray-600">PNG / JPG / JPEG (max 50MB)</p>
                            </>
                          )}
                          <input
                            ref={appUploadInputRef}
                            type="file"
                            accept="image/png,image/jpeg,image/jpg,image/svg+xml"
                            className="hidden"
                            onChange={handleAppImageUpload}
                          />
                        </div>

                        {!uploadedAppImage && (
                        <div className="rounded-xl border border-gray-200 bg-gray-50 p-3">
                          <p className="text-xs font-medium text-gray-700">App upload instructions:</p>
                          <ol className="mt-1 space-y-1 pl-4 text-xs text-gray-500 list-decimal">
                            <li>Capture or export the app screen you want to compare.</li>
                            <li>Make sure it matches the device size used in the Figma frame.</li>
                            <li>Upload the screenshot here to compare it directly against the design.</li>
                          </ol>
                        </div>
                        )}

                        {showCropScreenshotControls && uploadedAppImage && getUploadedAssetUrl(uploadedAppImage) && (
                          <div className="rounded-xl border border-emerald-100 bg-emerald-50/70 p-2.5">
                            <div className="mb-2 flex items-center justify-between gap-2">
                              <p className="text-sm font-bold text-gray-900">Crop from screenshot</p>
                              <p className="text-[11px] font-medium text-emerald-700">Device bars</p>
                            </div>
                            <div className="grid gap-1.5 sm:grid-cols-2">
                              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-emerald-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-emerald-200">
                                <input
                                  type="checkbox"
                                  checked={excludeTopSystemBar}
                                  onChange={(e) => setExcludeTopSystemBar(e.target.checked)}
                                  className="h-4 w-4 rounded border-gray-300 text-emerald-700 focus:ring-emerald-500"
                                />
                                <span className="text-sm font-semibold text-gray-900">Status bar</span>
                              </label>
                              <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-emerald-100 bg-white px-2.5 py-2 shadow-sm transition hover:border-emerald-200">
                                <input
                                  type="checkbox"
                                  checked={excludeBottomSystemBar}
                                  onChange={(e) => setExcludeBottomSystemBar(e.target.checked)}
                                  className="h-4 w-4 rounded border-gray-300 text-emerald-700 focus:ring-emerald-500"
                                />
                                <span className="text-sm font-semibold text-gray-900">Bottom bar</span>
                              </label>
                            </div>
                            {excludeTopSystemBar && (
                              <div className="mt-2 flex items-center gap-3 rounded-xl border border-emerald-100 bg-white p-2.5">
                                <label className="min-w-0 flex-1 text-xs font-regular text-gray-900">
                                  Uploaded Figma status bar height
                                </label>
                                <div className="flex min-w-0 flex-[1.4] items-center gap-2 rounded-lg border-2 border-gray-200 bg-white px-2.5 py-1.5 focus-within:border-emerald-500">
                                  <input
                                    type="number"
                                    min="0"
                                    max="200"
                                    value={uploadedFigmaStatusBarHeight}
                                    onChange={(e) => setUploadedFigmaStatusBarHeight(e.target.value)}
                                    className="min-w-0 flex-1 bg-transparent text-sm font-semibold text-gray-800 outline-none"
                                  />
                                  <span className="shrink-0 text-xs font-semibold text-gray-500">px</span>
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {pendingFigmaHistorySelection && uploadedImage && (
                  <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4">
                    <div className="w-full max-w-md overflow-hidden rounded-2xl bg-white shadow-2xl">
                      <div className="border-b border-gray-100 px-5 py-4">
                        <p className="text-lg font-bold text-gray-900">Replace current Figma upload?</p>
                        <p className="mt-1 text-sm text-gray-600">
                          This will replace <span className="font-semibold text-gray-900">{uploadedImage.filename}</span> with <span className="font-semibold text-gray-900">{pendingFigmaHistorySelection.filename}</span>.
                        </p>
                      </div>
                      <div className="grid grid-cols-2 gap-3 p-5">
                        <div className="rounded-xl border border-gray-200 bg-gray-50 p-2">
                          <p className="mb-2 text-xs font-semibold text-gray-500">Current</p>
                          <img
                            src={getUploadedAssetUrl(uploadedImage)}
                            alt={uploadedImage.filename}
                            className="h-28 w-full rounded-lg bg-white object-cover object-top"
                          />
                          <p className="mt-2 truncate text-xs font-semibold text-gray-900">{uploadedImage.filename}</p>
                        </div>
                        <div className="rounded-xl border border-fuchsia-200 bg-fuchsia-50 p-2">
                          <p className="mb-2 text-xs font-semibold text-fuchsia-700">New selection</p>
                          <img
                            src={getUploadedAssetUrl(pendingFigmaHistorySelection)}
                            alt={pendingFigmaHistorySelection.filename}
                            className="h-28 w-full rounded-lg bg-white object-cover object-top"
                          />
                          <p className="mt-2 truncate text-xs font-semibold text-gray-900">{pendingFigmaHistorySelection.filename}</p>
                        </div>
                      </div>
                      <div className="flex justify-end gap-2 border-t border-gray-100 px-5 py-4">
                        <button
                          type="button"
                          onClick={() => setPendingFigmaHistorySelection(null)}
                          className="rounded-lg px-4 py-2 text-sm font-semibold text-gray-600 hover:bg-gray-100"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => selectFigmaHistoryImage(pendingFigmaHistorySelection)}
                          className="rounded-lg bg-fuchsia-600 px-4 py-2 text-sm font-semibold text-white shadow-sm hover:bg-fuchsia-700"
                        >
                          Replace
                        </button>
                      </div>
                    </div>
                  </div>
                )}

                {showUploadedFigmaPreview && uploadedImage && getUploadedAssetUrl(uploadedImage) && (
                  <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
                    <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
                      <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-gray-900">{uploadedImage.filename}</p>
                          <p className="text-xs text-gray-500">Uploaded Figma design</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <a
                            href={getUploadedAssetUrl(uploadedImage)}
                            download={uploadedImage.filename || 'uploaded-figma-design.png'}
                            className="inline-flex items-center gap-2 rounded-lg border border-fuchsia-200 bg-fuchsia-50 px-3 py-1.5 text-sm font-semibold text-fuchsia-700 hover:bg-fuchsia-100"
                          >
                            <Download className="h-4 w-4" />
                            Download
                          </a>
                          <button
                            type="button"
                            onClick={() => setShowUploadedFigmaPreview(false)}
                            className="rounded-lg px-3 py-1.5 text-sm font-semibold text-gray-600 hover:bg-gray-100"
                          >
                            Close
                          </button>
                        </div>
                      </div>
                      <div className="overflow-auto bg-slate-100 p-4">
                        <img
                          src={getUploadedAssetUrl(uploadedImage)}
                          alt="Uploaded Figma design full preview"
                          className="mx-auto max-h-[78vh] max-w-full rounded-xl bg-white object-contain shadow-lg"
                        />
                      </div>
                    </div>
                  </div>
                )}

                {showUploadedWebsitePreview && uploadedWebsiteImage && getUploadedAssetUrl(uploadedWebsiteImage) && (
                  <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
                    <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
                      <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-gray-900">{uploadedWebsiteImage.filename}</p>
                          <p className="text-xs text-gray-500">Uploaded website screenshot</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <a
                            href={getUploadedAssetUrl(uploadedWebsiteImage)}
                            download={uploadedWebsiteImage.filename || 'uploaded-website-screenshot.png'}
                            className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-sm font-semibold text-emerald-700 hover:bg-emerald-100"
                          >
                            <Download className="h-4 w-4" />
                            Download
                          </a>
                          <button
                            type="button"
                            onClick={() => setShowUploadedWebsitePreview(false)}
                            className="rounded-lg px-3 py-1.5 text-sm font-semibold text-gray-600 hover:bg-gray-100"
                          >
                            Close
                          </button>
                        </div>
                      </div>
                      <div className="overflow-auto bg-slate-100 p-4">
                        <img
                          src={getUploadedAssetUrl(uploadedWebsiteImage)}
                          alt="Uploaded website screenshot full preview"
                          className="mx-auto max-h-[78vh] max-w-full rounded-xl bg-white object-contain shadow-lg"
                        />
                      </div>
                    </div>
                  </div>
                )}

                {showUploadedAppPreview && uploadedAppImage && getUploadedAssetUrl(uploadedAppImage) && (
                  <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 p-4">
                    <div className="flex max-h-[92vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl bg-white shadow-2xl">
                      <div className="flex items-center justify-between border-b border-gray-100 px-5 py-4">
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-gray-900">{uploadedAppImage.filename}</p>
                          <p className="text-xs text-gray-500">Uploaded app screenshot</p>
                        </div>
                        <div className="flex items-center gap-2">
                          <a
                            href={getUploadedAssetUrl(uploadedAppImage)}
                            download={uploadedAppImage.filename || 'uploaded-app-screenshot.png'}
                            className="inline-flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-sm font-semibold text-emerald-700 hover:bg-emerald-100"
                          >
                            <Download className="h-4 w-4" />
                            Download
                          </a>
                          <button
                            type="button"
                            onClick={() => setShowUploadedAppPreview(false)}
                            className="rounded-lg px-3 py-1.5 text-sm font-semibold text-gray-600 hover:bg-gray-100"
                          >
                            Close
                          </button>
                        </div>
                      </div>
                      <div className="overflow-auto bg-slate-100 p-4">
                        <img
                          src={getUploadedAssetUrl(uploadedAppImage)}
                          alt="Uploaded app screenshot full preview"
                          className="mx-auto max-h-[78vh] max-w-full rounded-xl bg-white object-contain shadow-lg"
                        />
                      </div>
                    </div>
                  </div>
                )}

              </div>
            </div>

            {/* Advanced Settings */}
            <div className="border border-gray-200 rounded-xl overflow-hidden">
                <button
                  type="button"
                  onClick={() => setShowAdvanced(!showAdvanced)}
                  className="w-full flex items-center justify-between px-4 py-3 bg-gray-50 hover:bg-gray-100 transition-colors"
                >
                  <div className="flex items-center gap-3">
                    <Settings className="w-5 h-5 text-gray-500" />
                    <span className="font-medium text-gray-700">Advanced Settings</span>
                  </div>
                  {showAdvanced ? (
                    <ChevronUp className="w-5 h-5 text-gray-400" />
                  ) : (
                    <ChevronDown className="w-5 h-5 text-gray-400" />
                  )}
                </button>

                {showAdvanced && (
                  implementationTarget === 'website' && websiteSource === 'url' ? (
                    <div className="p-4 bg-white border-t border-gray-200 space-y-4">
                      <div>
                        <label className="text-sm font-medium text-gray-700 mb-2 block">
                          Comparison Mode
                        </label>
                        <select
                          value={comparisonMode}
                          onChange={(e) => setComparisonMode(e.target.value)}
                          className="w-full px-4 py-2.5 bg-gray-50 border-2 border-gray-200 rounded-lg focus:border-primary-500 focus:bg-white transition-all outline-none cursor-pointer"
                        >
                          <option value="hybrid">Hybrid (Recommended)</option>
                          <option value="structural">Structural Only</option>
                          <option value="visual">Visual Only</option>
                        </select>
                      </div>

                      {figmaSource === 'link' && (
                        <div className="flex items-center gap-3 p-3 bg-amber-50 border border-amber-100 rounded-lg">
                          <div className="relative flex items-start">
                            <div className="flex items-center h-5">
                              <input
                                id="forceRefresh"
                                type="checkbox"
                                checked={forceRefresh}
                                onChange={(e) => setForceRefresh(e.target.checked)}
                                className="w-4 h-4 text-primary-600 bg-gray-100 border-gray-300 rounded focus:ring-primary-500 focus:ring-2"
                              />
                            </div>
                            <div className="ml-3 text-sm">
                              <label htmlFor="forceRefresh" className="font-medium text-gray-700 block">
                                Force Refresh Data
                              </label>
                              <p className="text-gray-500 text-xs mt-0.5">
                                Bypasses the 7-day cache and fetches fresh data from Figma. Same token is limited by the configured cooldown ({cooldownWindowSeconds}s).
                              </p>
                              {forceRefreshCooldownSeconds > 0 && (
                                <p className="text-rose-600 text-xs mt-1 font-medium">
                                  Force refresh available in {formatCooldown(forceRefreshCooldownSeconds)} for this token.
                                </p>
                              )}
                            </div>
                          </div>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="p-4 bg-white border-t border-gray-200 space-y-4">
                      {figmaSource === 'link' ? (
                        <div className="flex items-center gap-3 p-3 bg-amber-50 border border-amber-100 rounded-lg">
                          <div className="relative flex items-start">
                            <div className="flex items-center h-5">
                              <input
                                id="forceRefresh"
                                type="checkbox"
                                checked={forceRefresh}
                                onChange={(e) => setForceRefresh(e.target.checked)}
                                className="w-4 h-4 text-primary-600 bg-gray-100 border-gray-300 rounded focus:ring-primary-500 focus:ring-2"
                              />
                            </div>
                            <div className="ml-3 text-sm">
                              <label htmlFor="forceRefresh" className="font-medium text-gray-700 block">
                                Force Refresh Data
                              </label>
                              <p className="text-gray-500 text-xs mt-0.5">
                                Bypasses the 7-day cache and fetches fresh data from Figma. Same token is limited by the configured cooldown ({cooldownWindowSeconds}s).
                              </p>
                              {forceRefreshCooldownSeconds > 0 && (
                                <p className="text-rose-600 text-xs mt-1 font-medium">
                                  Force refresh available in {formatCooldown(forceRefreshCooldownSeconds)} for this token.
                                </p>
                              )}
                            </div>
                          </div>
                        </div>
                      ) : (
                        <p className="text-sm text-gray-600">
                          Advanced settings are only available when Figma Design is set to "Token & Link" mode.
                        </p>
                      )}
                    </div>
                  )
                )}
              </div>

            {figmaSource === 'link' && forceRefreshCooldownSeconds > 0 && (
              <div className="px-4 py-3 rounded-xl border border-rose-200 bg-rose-50 flex items-center justify-between">
                <p className="text-sm font-medium text-rose-700">Token cooldown active</p>
                <p className="text-sm font-semibold text-rose-700">{formatCooldown(forceRefreshCooldownSeconds)}</p>
              </div>
            )}

            {/* Submit Button */}
            <button
              type="submit"
              disabled={loading || isComparisonLocked}
              className="w-full py-4 bg-gradient-to-r from-primary-600 to-purple-600 hover:from-primary-700 hover:to-purple-700 text-white font-semibold rounded-xl shadow-lg shadow-primary-200 hover:shadow-xl hover:shadow-primary-300 transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-3 group"
            >
              {loading ? (
                <>
                  <div className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Analyzing...</span>
                </>
              ) : isComparisonLocked ? (
                <>
                  <span>Comparison Limit Reached</span>
                </>
              ) : (
                <>
                  <Play className="w-5 h-5 group-hover:scale-110 transition-transform" />
                  <span>Start Comparison</span>
                </>
              )}
            </button>
          </form>
        </div>
      </div>

      {/* Feature Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mt-8">
        <div className="group bg-white rounded-xl p-5 border border-gray-200 hover:border-primary-200 hover:shadow-lg hover:shadow-primary-100/50 transition-all">
          <div className="w-12 h-12 bg-gradient-to-br from-pink-500 to-rose-500 rounded-xl flex items-center justify-center mb-4 group-hover:scale-110 transition-transform shadow-lg shadow-pink-200">
            <Palette className="w-6 h-6 text-white" />
          </div>
          <h3 className="font-semibold text-gray-900 mb-2">Color Analysis</h3>
          <p className="text-sm text-gray-600 leading-relaxed">
            Detects color inconsistencies and brand guideline violations with precision
          </p>
        </div>
        <div className="group bg-white rounded-xl p-5 border border-gray-200 hover:border-primary-200 hover:shadow-lg hover:shadow-primary-100/50 transition-all">
          <div className="w-12 h-12 bg-gradient-to-br from-blue-500 to-indigo-500 rounded-xl flex items-center justify-center mb-4 group-hover:scale-110 transition-transform shadow-lg shadow-blue-200">
            <Ruler className="w-6 h-6 text-white" />
          </div>
          <h3 className="font-semibold text-gray-900 mb-2">Spacing & Layout</h3>
          <p className="text-sm text-gray-600 leading-relaxed">
            Identifies spacing, alignment, and dimension differences automatically
          </p>
        </div>
        <div className="group bg-white rounded-xl p-5 border border-gray-200 hover:border-primary-200 hover:shadow-lg hover:shadow-primary-100/50 transition-all">
          <div className="w-12 h-12 bg-gradient-to-br from-amber-500 to-orange-500 rounded-xl flex items-center justify-center mb-4 group-hover:scale-110 transition-transform shadow-lg shadow-amber-200">
            <Type className="w-6 h-6 text-white" />
          </div>
          <h3 className="font-semibold text-gray-900 mb-2">Typography</h3>
          <p className="text-sm text-gray-600 leading-relaxed">
            Compares fonts, sizes, weights, and text properties across designs
          </p>
        </div>
      </div>
    </div>
  )
}
