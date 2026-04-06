import { useState, useEffect, useRef } from 'react'
import { Play, Figma, Globe, Settings, Clock, Sparkles, Palette, Ruler, Type, ChevronDown, ChevronUp, Zap } from 'lucide-react'
import { toast } from 'react-toastify'
import axios from 'axios'
import FigmaOAuth from './FigmaOAuth'

interface CachedFormData {
  figmaUrl: string
  figmaToken: string
  figmaNodeId?: string
  websiteUrl: string
  viewportWidth: string
  viewportHeight: string
  comparisonMode: string
  screenshotMode?: 'fullpage' | 'component'
  componentSelector?: string
  loginScript?: string
}

interface ComparisonFormProps {
  onComparisonStart: (result: { jobId: string; status: string }, formData: CachedFormData) => void
  cachedData: CachedFormData | null
  onShowHistory?: () => void
}

const COMPONENT_SELECTOR_SUGGESTION_KEY = 'pixel_perfect_component_selector_suggestion'
const LAST_FIGMA_TOKEN_KEY = 'pixel_perfect_last_figma_token'
const LAST_LOGIN_SCRIPT_KEY = 'pixel_perfect_last_login_script'
const LAST_LOGIN_ENABLED_KEY = 'pixel_perfect_last_login_enabled'
const LAST_COMPONENT_SELECTOR_KEY = 'pixel_perfect_last_component_selector'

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

const getStoredLoginEnabled = (): boolean => {
  try {
    return localStorage.getItem(LAST_LOGIN_ENABLED_KEY) === '1'
  } catch {
    return false
  }
}

const getStoredComponentSelector = (): string => {
  try {
    return localStorage.getItem(LAST_COMPONENT_SELECTOR_KEY) || ''
  } catch {
    return ''
  }
}

interface SelectorSuggestionPayload {
  selector: string
  autoRetry?: boolean
}

export default function ComparisonForm({ onComparisonStart, cachedData, onShowHistory }: ComparisonFormProps) {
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
  const [hasOAuthToken, setHasOAuthToken] = useState(false)
  const [useOAuth, setUseOAuth] = useState(true)
  const [enableLogin, setEnableLogin] = useState(getStoredLoginEnabled())
  const [loginScript, setLoginScript] = useState(getStoredLoginScript())
  const [screenshotMode, setScreenshotMode] = useState<'fullpage' | 'component'>(cachedData?.screenshotMode || 'fullpage')
  const [componentSelector, setComponentSelector] = useState(cachedData?.componentSelector || getStoredComponentSelector())
  const [autoRetryPending, setAutoRetryPending] = useState(false)
  const [autoRetrySelector, setAutoRetrySelector] = useState('')

  const [figmaSource, setFigmaSource] = useState<'link' | 'upload'>('link')
  const [uploadedImage, setUploadedImage] = useState<{
    file_id: string
    filename: string
    upload_path: string
    relative_path: string
    file_type: string
  } | null>(null)
  const [uploadingImage, setUploadingImage] = useState(false)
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
  const websiteFileInputRef = useRef<HTMLInputElement>(null)
  const formRef = useRef<HTMLFormElement>(null)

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

      setUploadedImage({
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
      setUploadingImage(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }

  const clearUploadedImage = () => {
    setUploadedImage(null)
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
      setScreenshotMode(cachedData.screenshotMode || 'fullpage')
      setComponentSelector(cachedData.componentSelector || getStoredComponentSelector())
      const restoredLoginScript = (cachedData.loginScript || '').trim()
      const fallbackScript = getStoredLoginScript().trim()
      const finalScript = restoredLoginScript || fallbackScript
      setLoginScript(finalScript)
      setEnableLogin(Boolean(finalScript) || getStoredLoginEnabled())
    }
  }, [cachedData])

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

    try {
      let figmaInput: any

      if (figmaSource === 'link') {
        let accessToken = figmaToken
        if (hasOAuthToken && useOAuth) {
          try {
            const tokenResponse = await axios.get('/api/v1/oauth/token')
            accessToken = tokenResponse.data.access_token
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
      } else {
        figmaInput = {
          type: 'file',
          value: uploadedImage?.relative_path || uploadedImage?.upload_path,
        }
      }

      let websiteInput: any
      if (websiteSource === 'url') {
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

      const response = await axios.post('/api/v1/compare', {
        figma_input: figmaInput,
        website_input: websiteInput,
        options: {
          viewport: {
            width: parseInt(viewportWidth),
            height: parseInt(viewportHeight),
          },
          comparison_mode: comparisonMode,
          tolerance: {
            color: 5,
            spacing: 2,
            dimension: 2,
          },
          include_screenshots: true,
          generate_html_report: true,
          force_refresh: forceRefresh,
          login_script: enableLogin ? loginScript : null,
          screenshot_mode: screenshotMode,
          component_selector: screenshotMode === 'component' ? componentSelector.trim() : null,
        },
      })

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
        const scriptToPersist = loginScript.trim()
        localStorage.setItem(LAST_LOGIN_SCRIPT_KEY, scriptToPersist)
        localStorage.setItem(LAST_LOGIN_ENABLED_KEY, enableLogin ? '1' : '0')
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
          websiteUrl,
          viewportWidth,
          viewportHeight,
          comparisonMode,
          screenshotMode,
          componentSelector: screenshotMode === 'component' ? componentSelector.trim() : '',
          loginScript: enableLogin ? loginScript.trim() : '',
        }
      )
    } catch (error: any) {
      console.error('Error starting comparison:', error)
      toast.error(error.response?.data?.detail || 'Failed to start comparison')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="max-w-4xl mx-auto">
      {/* Hero Section */}
      <div className="text-center mb-8">
        <h1 className="text-3xl md:text-4xl font-bold text-gray-900 mb-3">
          Compare Your <span className="text-transparent bg-clip-text bg-gradient-to-r from-primary-600 to-purple-600">Design</span> to Reality
        </h1>
        <span className="text-gray-600 max-w-2xl mx-auto">
          Instantly detect visual inconsistencies between your Figma designs and live website implementation
        </span>
      </div>

      {/* Main Form Card */}
      <div className="bg-white rounded-2xl shadow-xl border border-gray-100 overflow-hidden">
        {/* Card Header */}
        <div className="bg-gradient-to-r from-primary-600 via-primary-700 to-purple-700 px-6 py-5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="p-2 bg-white/20 rounded-lg backdrop-blur-sm">
                <Zap className="w-5 h-5 text-white" />
              </div>
              <div>
                <h2 className="text-xl font-semibold text-white">New Comparison</h2>
                <p className="text-primary-100 text-sm">Enter your design and website details</p>
              </div>
            </div>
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

        <div className="p-6 md:p-8">
          {cachedData && (
            <div className="mb-6 px-4 py-3 bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-200 rounded-xl flex items-center gap-3">
              <div className="p-1.5 bg-blue-100 rounded-lg">
                <Sparkles className="w-4 h-4 text-blue-600" />
              </div>
              <span className="text-sm text-blue-700 font-medium">Previous inputs restored automatically</span>
            </div>
          )}

          {/* OAuth Section */}
          <div className="mb-8 p-4 bg-gradient-to-r from-gray-50 to-slate-50 rounded-xl border border-gray-200">
            <FigmaOAuth onTokenChange={setHasOAuthToken} />
          </div>

          <form ref={formRef} onSubmit={handleSubmit} className="space-y-8">
            {/* Figma Input Section */}
            <div className="space-y-4">
              <div className="flex items-center gap-3 mb-4">
                <div className="p-2.5 bg-gradient-to-br from-purple-500 to-pink-500 rounded-xl shadow-lg shadow-purple-200">
                  <Figma className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h3 className="font-semibold text-gray-900">Figma Design</h3>
                </div>
              </div>

              <div className="flex gap-2 mb-4 text-sm">
                <button
                  type="button"
                  onClick={() => setFigmaSource('link')}
                  className={`px-4 py-2 rounded-lg border ${figmaSource === 'link' ? 'bg-primary-950 text-white border-purple-400' : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-100'}`}
                >
                  Link & Token
                </button>

                <button
                  type="button"
                  onClick={() => setFigmaSource('upload')}
                  className={`px-4 py-2 rounded-lg border ${figmaSource === 'upload' ? 'bg-primary-950 text-white border-purple-400' : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-100'}`}
                >
                  Upload
                </button>
              </div>

              {figmaSource === 'link' ? (
                <>
                  <div className="relative">
                    <p className="text-xs text-gray-800 mt-2 flex items-start gap-1.5 relative mb-2">
                      <span>Paste your Figma file or frame URL</span>
                    </p>
                    <input
                      type="url"
                      value={figmaUrl}
                      onChange={(e) => setFigmaUrl(e.target.value)}
                      placeholder="https://www.figma.com/design/ABC123/Design-Name?node-id=123-456"
                      className="w-full px-4 py-3.5 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-primary-500 focus:bg-white focus:ring-4 focus:ring-primary-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                      required
                    />
                  </div>

                  <div className="pl-4 border-l-2 border-gray-200">
                    <label className="text-sm font-medium text-gray-600 mb-2 block flex items-center gap-2">
                      <span>Frame/Node ID</span>
                      <span className="px-2 py-0.5 bg-amber-100 text-amber-700 text-xs rounded-full">Recommended for large files</span>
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
                      <span>Specify a node ID to compare only that frame. Auto-extracted from URL if present.</span>
                    </p>
                  </div>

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
                </>
              ) : (
                                <div className="space-y-4">
                  <div className="h-44 rounded-xl border-2 border-dashed border-primary-980 bg-primary-940 flex flex-col items-center justify-center gap-3 px-6 py-4 text-center">
                    {uploadedImage ? (
                      <div className="w-full">
                        <div className="text-sm font-semibold text-gray-800">{uploadedImage.filename}</div>
                        <div className="text-xs text-gray-600 mb-3">{uploadedImage.file_type}</div>
                        <button
                          type="button"
                          onClick={clearUploadedImage}
                          className="px-4 py-2 text-xs font-medium bg-red-100 text-red-700 rounded-lg"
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
                        <p className="text-xs text-gray-600">PNG / JPG / JPEG / SVG (max 50MB)</p>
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
                </div>
              )}
            </div>

            {/* Divider */}
            <div className="relative">
              <div className="absolute inset-0 flex items-center">
                <div className="w-full border-t border-gray-200"></div>
              </div>
              <div className="relative flex justify-center">
                <span className="px-4 bg-white text-gray-500 text-xl font-medium">COMPARE WITH</span>
              </div>
            </div>

            {/* Website Input Section */}
            <div className="space-y-4">
              <div className="flex items-center gap-3 mb-4">
                <div className="p-2.5 bg-gradient-to-br from-emerald-500 to-teal-500 rounded-xl shadow-lg shadow-emerald-200">
                  <Globe className="w-5 h-5 text-white" />
                </div>
                <div>
                  <h3 className="font-semibold text-gray-900">Website</h3>
                </div>
              </div>

              <div className="flex gap-2 mb-4 text-sm">
                <button
                  type="button"
                  onClick={() => setWebsiteSource('url')}
                  className={`px-4 py-2 rounded-lg border ${websiteSource === 'url' ? 'bg-emerald-700 text-white border-emerald-100' : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-100'}`}
                >
                  Website
                </button>

                <button
                  type="button"
                  onClick={() => setWebsiteSource('upload')}
                  className={`px-4 py-2 rounded-lg border ${websiteSource === 'upload' ? 'bg-emerald-700 text-white border-emerald-100' : 'bg-white text-gray-600 border-gray-200 hover:bg-gray-100'}`}
                >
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
                      value={websiteUrl}
                      onChange={(e) => setWebsiteUrl(e.target.value)}
                      placeholder="https://example.com"
                      className="w-full px-4 py-3.5 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100 transition-all outline-none text-gray-900 placeholder-gray-400"
                      required
                    />
                  </div>

                  {/* Private Login Section */}
                  <div className="space-y-3">
                    <label className="flex items-center gap-3 cursor-pointer group">
                      <div className="relative">
                        <input
                          type="checkbox"
                          checked={enableLogin}
                          onChange={(e) => setEnableLogin(e.target.checked)}
                          className="sr-only peer"
                        />
                        <div className="w-10 h-6 bg-gray-200 rounded-full peer-checked:bg-emerald-500 transition-colors"></div>
                        <div className="absolute left-1 top-1 w-4 h-4 bg-white rounded-full shadow peer-checked:translate-x-4 transition-transform"></div>
                      </div>
                      <span className="text-sm text-gray-700 group-hover:text-gray-900">
                        Add private facing login
                      </span>
                    </label>

                    {enableLogin && (
                      <div className="pl-4 border-l-2 border-emerald-200">
                        <label className="text-xs font-medium text-gray-700 mb-2 block">
                          Login Script
                        </label>
                        <textarea
                          value={loginScript}
                          onChange={(e) => setLoginScript(e.target.value)}
                          placeholder={`Example Code:
await page.getByRole('textbox', { name: 'Email' }).click();
await page.getByRole('textbox', { name: 'Email' }).fill('test@gmail.com');
await page.getByRole('textbox', { name: 'Password' }).click();
await page.getByRole('textbox', { name: 'Password' }).fill('yourPasswordHere');
await page.getByRole('button', { name: 'Sign in' }).click();
await page.waitForTimeout(1500); 
await page.goto('http://yourWebsite/dashboard', {waitUntil:'networkidle',timeout: 30000 });
`}
                          rows={5}
                          className="w-full px-4 py-3 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100 transition-all outline-none text-gray-900 placeholder-gray-400 text-sm font-mono"
                          required
                        />
                        <p className="text-xs text-gray-500 mt-2">
                          INSTRUCTION:Download Playwright CRX web extension then record to get the automatic JS code.
                        </p>
                        <p className="text-xs text-gray-500 mt-2">
                          Use simple commands (fill/click/wait/goto) or paste raw Playwright JavaScript code. The system will automatically detect the format.
                        </p>
                      </div>
                    )}
                  </div>

                  {/* Screenshot Mode */}
                  <div className="space-y-3">
                    <p className="text-xs font-medium text-gray-700">Screenshot Mode</p>
                    <div className="flex flex-col sm:flex-row gap-4">
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="screenshotMode"
                          value="fullpage"
                          checked={screenshotMode === 'fullpage'}
                          onChange={() => setScreenshotMode('fullpage')}
                          className="text-emerald-600 focus:ring-emerald-500"
                        />
                        <span className="text-sm text-gray-700">FullPageScreenshot</span>
                      </label>
                      <label className="flex items-center gap-2 cursor-pointer">
                        <input
                          type="radio"
                          name="screenshotMode"
                          value="component"
                          checked={screenshotMode === 'component'}
                          onChange={() => setScreenshotMode('component')}
                          className="text-emerald-600 focus:ring-emerald-500"
                        />
                        <span className="text-sm text-gray-700">Component Based Locator</span>
                      </label>
                    </div>

                    {screenshotMode === 'component' && (
                      <div className="pl-4 border-l-2 border-emerald-200">
                        <label className="text-xs font-medium text-gray-700 mb-2 block">
                          Comp based selector provide the locator
                        </label>
                        <textarea
                          value={componentSelector}
                          onChange={(e) => setComponentSelector(e.target.value)}
                          placeholder={`Example Locator or selector:
#hero-section| body | flex items-start justify-between gap-4
`}
                          rows={2}
                          className="w-full px-4 py-3 bg-gray-50 border-2 border-gray-200 rounded-xl focus:border-emerald-500 focus:bg-white focus:ring-4 focus:ring-emerald-100 transition-all outline-none text-gray-900 placeholder-gray-400 text-sm font-mono"
                          required={screenshotMode === 'component'}
                        />

                        <p className="text-xs text-gray-500 mt-2">
                          Use Selectors for the particular compnent like id , class , aria-label and etc
                        </p>
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="space-y-4">
                  <div className="h-44  rounded-xl border-2 border-dashed border-emerald-300 bg-emerald-50 flex flex-col items-center justify-center gap-3 px-6 py-4 text-center">
                    {uploadedWebsiteImage ? (
                      <div className="w-full">
                        <div className="text-sm font-semibold text-gray-800">{uploadedWebsiteImage.filename}</div>
                        <div className="text-xs text-gray-600 mb-3">{uploadedWebsiteImage.file_type}</div>
                        <button
                          type="button"
                          onClick={clearUploadedWebsiteImage}
                          className="px-4 py-2 text-xs font-medium bg-red-100 text-red-700 rounded-lg"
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
                        <p className="text-xs text-gray-600">PNG / JPG / JPEG / SVG (max 50MB)</p>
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
                </div>
              )}
            </div>

            {websiteSource === 'url' && (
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
            )}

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
                  websiteSource === 'url' ? (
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
                                Bypasses the 7-day cache and fetches fresh data from the website. Slower but ensures latest content.
                              </p>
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
                                Bypasses the 7-day cache and fetches fresh data from the website. Slower but ensures latest content.
                              </p>
                            </div>
                          </div>
                        </div>
                      ) : (
                        <p className="text-sm text-gray-600">
                          Advanced settings are only available when Figma Design is set to "Link & Token" mode.
                        </p>
                      )}
                    </div>
                  )
                )}
              </div>

            {/* Submit Button */}
            <button
              type="submit"
              disabled={loading}
              className="w-full py-4 bg-gradient-to-r from-primary-600 to-purple-600 hover:from-primary-700 hover:to-purple-700 text-white font-semibold rounded-xl shadow-lg shadow-primary-200 hover:shadow-xl hover:shadow-primary-300 transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-3 group"
            >
              {loading ? (
                <>
                  <div className="w-5 h-5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  <span>Analyzing...</span>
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
