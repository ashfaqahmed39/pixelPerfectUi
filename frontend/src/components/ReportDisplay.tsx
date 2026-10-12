import { useState, useEffect, useRef, useCallback } from 'react'
import { ArrowLeft, Download, AlertCircle, AlertTriangle, Info, Loader2, ImageOff, Layers, Sparkles, SplitSquareHorizontal, TrendingUp, ChevronDown, Ban } from 'lucide-react'
import { useLocation, useNavigate } from 'react-router-dom'
import axios from 'axios'
import { toast } from 'react-toastify'
import DiffViewer from './DiffViewer'
import { useAuth } from '../context/AuthContext'
import type { DiffReport } from '../types/report'
import type { CachedFormData } from '../types/comparisonForm'
import { saveCompletedPrivateLogin } from '../utils/privateLoginStorage'
import { trackEvent } from '../analytics/googleAnalytics'
import {
  DEFAULT_REPORT_VIEW_DEFAULTS,
  REPORT_VIEW_LABELS,
  normalizeReportViewTargetDefaults,
  type DifferenceHeightMode,
  type ReportViewDefaults,
  type ReportViewMode,
} from '../types/reportView'

interface ReportDisplayProps {
  jobId: string
  onBack: () => void
  fromHistory?: boolean  // If true, skip progress polling and fetch report directly
  retryFormData?: CachedFormData | null
}

const COMPONENT_SELECTOR_SUGGESTION_KEY = 'pixel_perfect_component_selector_suggestion'
const WEBSITE_URL_HISTORY_KEY = 'pixel_perfect_website_url_history'
const ignoredDifferencesStorageKey = (jobId: string) => `pixel_perfect_ignored_differences_${jobId}`
interface SelectorSuggestionPayload {
  selector: string
  autoRetry?: boolean
}

const stringifyCsvValue = (value: unknown): string => {
  if (value === null || value === undefined) return ''
  if (typeof value === 'string') return value
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

const escapeCsvCell = (value: string): string => `"${value.replace(/"/g, '""')}"`

const stripComparisonFailedPrefix = (message: string): string =>
  (message || '').replace(/^Comparison Failed:\s*/i, '').trim()

const persistWebsiteUrlHistory = (url: string): void => {
  const normalized = (url || '').trim()
  if (!normalized || !/^https?:\/\//i.test(normalized)) return

  try {
    const raw = localStorage.getItem(WEBSITE_URL_HISTORY_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    const existing = Array.isArray(parsed) ? parsed.filter((value): value is string => typeof value === 'string') : []

    const deduped = [normalized, ...existing.filter((value) => value !== normalized)].slice(0, 10)
    localStorage.setItem(WEBSITE_URL_HISTORY_KEY, JSON.stringify(deduped))
  } catch {
    // Ignore localStorage failures silently.
  }
}

const extractSelectorOptions = (message: string): string[] => {
  const marker = 'SELECTOR_OPTIONS_JSON='
  const markerIndex = message.indexOf(marker)
  if (markerIndex === -1) return []

  const afterMarker = message.slice(markerIndex + marker.length).trimStart()
  if (!afterMarker.startsWith('[')) return []

  let depth = 0
  let inString = false
  let escaping = false
  let endIndex = -1

  for (let i = 0; i < afterMarker.length; i += 1) {
    const ch = afterMarker[i]

    if (inString) {
      if (escaping) {
        escaping = false
      } else if (ch === '\\') {
        escaping = true
      } else if (ch === '"') {
        inString = false
      }
      continue
    }

    if (ch === '"') {
      inString = true
      continue
    }
    if (ch === '[') {
      depth += 1
      continue
    }
    if (ch === ']') {
      depth -= 1
      if (depth === 0) {
        endIndex = i + 1
        break
      }
    }
  }

  if (endIndex === -1) return []

  try {
    const parsed = JSON.parse(afterMarker.slice(0, endIndex))
    if (!Array.isArray(parsed)) return []
    const normalized = parsed
      .map((item) => (typeof item === 'string' ? item.trim() : ''))
      .filter(Boolean)
    return Array.from(new Set(normalized))
  } catch {
    return []
  }
}

const stripSelectorOptionsPayload = (message: string): string => {
  const marker = 'SELECTOR_OPTIONS_JSON='
  const markerIndex = message.indexOf(marker)
  if (markerIndex === -1) return message
  return message.slice(0, markerIndex).trimEnd()
}

export default function ReportDisplay({
  jobId,
  onBack,
  fromHistory = false,
  retryFormData = null
}: ReportDisplayProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const { user, refreshUser } = useAuth()
  const [report, setReport] = useState<DiffReport | null>(null)
  const [progress, setProgress] = useState(0)
  const [displayProgress, setDisplayProgress] = useState(0)  // Smoothed progress for display
  const [progressMessage, setProgressMessage] = useState('Initializing...')
  const [currentStep, setCurrentStep] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [viewMode, setViewMode] = useState<ReportViewMode>('split')
  const [splitPosition, setSplitPosition] = useState(50)
  const splitContainerRef = useRef<HTMLDivElement>(null)
  const websiteImageRef = useRef<HTMLImageElement>(null)
  const [isDragging, setIsDragging] = useState(false)
  const [containerWidth, setContainerWidth] = useState<number>(0)
  const [overlayOpacity, setOverlayOpacity] = useState(50)
  const [diffLoading, setDiffLoading] = useState(false)
  const [visualModeLoading, setVisualModeLoading] = useState(false)
  const [diffThreshold, setDiffThreshold] = useState(20)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [figmaImageError, setFigmaImageError] = useState(false)
  const [websiteImageError, setWebsiteImageError] = useState(false)
  const [toastShown, setToastShown] = useState(false)
  const [retryingSelector, setRetryingSelector] = useState<string | null>(null)
  const [diffFilter, setDiffFilter] = useState<'all' | 'critical' | 'warning' | 'info' | 'ignored'>('all')
  const [ignoredDifferenceIds, setIgnoredDifferenceIds] = useState<Set<string>>(new Set())
  const [isDownloadMenuOpen, setIsDownloadMenuOpen] = useState(false)
  const [isCancelling, setIsCancelling] = useState(false)
  const [showStopConfirm, setShowStopConfirm] = useState(false)
  const [progressPollingStopped, setProgressPollingStopped] = useState(false)
  const differencesSectionRef = useRef<HTMLDivElement>(null)
  const downloadMenuRef = useRef<HTMLDivElement>(null)
  const appliedReportViewDefaultRef = useRef('')
  const [reportViewDefaults, setReportViewDefaults] = useState<ReportViewDefaults>(DEFAULT_REPORT_VIEW_DEFAULTS)
  const [reportViewDefaultsLoaded, setReportViewDefaultsLoaded] = useState(false)
  const isComparingStepsRoute = location.pathname.startsWith('/comparing-steps/')
  const implementationTarget = report?.implementation_target || report?.run_context?.implementation_target || retryFormData?.implementationTarget || 'website'
  const activeReportViewDefaults = implementationTarget === 'app' ? reportViewDefaults.app : reportViewDefaults.website
  const reportViewOrder = activeReportViewDefaults.order

  useEffect(() => {
    setProgressPollingStopped(false)
  }, [jobId, isComparingStepsRoute])

  useEffect(() => {
    let cancelled = false

    axios.get<ReportViewDefaults>('/api/v1/report-view-defaults')
      .then((response) => {
        if (cancelled) return
        setReportViewDefaults({
          website: normalizeReportViewTargetDefaults(response.data?.website),
          app: normalizeReportViewTargetDefaults(response.data?.app),
        })
      })
      .catch(() => {
        if (!cancelled) setReportViewDefaults(DEFAULT_REPORT_VIEW_DEFAULTS)
      })
      .finally(() => {
        if (!cancelled) setReportViewDefaultsLoaded(true)
      })

    return () => {
      cancelled = true
    }
  }, [])

  const isCancelledState = useCallback((status?: string, message?: string, error?: string): boolean => {
    const joined = `${status || ''} ${message || ''} ${error || ''}`.toLowerCase()
    return joined.includes('cancelled') || joined.includes('stopped by user')
  }, [])

  const routeToNotFound = useCallback(() => {
    navigate('/404', { replace: true })
  }, [navigate])

  const stopComparison = async () => {
    if (!isComparingStepsRoute || isCancelling) return
    setIsCancelling(true)
    toast.info('Stopping comparison...')
    navigate('/compare', { replace: true })

    void axios.post(`/api/v1/job/${jobId}/cancel`, undefined, { timeout: 5000 })
      .then(async () => {
        try {
          await refreshUser()
        } catch {
          // Ignore refresh errors after cancellation.
        }
      })
      .catch(() => {
        // User already moved away; failure will naturally stop at next backend check.
      })
  }

  const preloadImage = useCallback((src: string): Promise<void> => {
    return new Promise((resolve, reject) => {
      const img = new Image()
      let settled = false

      const finish = (ok: boolean) => {
        if (settled) return
        settled = true
        if (ok) resolve()
        else reject(new Error(`Failed to load image: ${src}`))
      }

      img.onload = () => finish(true)
      img.onerror = () => finish(false)
      img.src = src

      if (img.complete) {
        finish((img.naturalWidth || 0) > 0)
      }
    })
  }, [])

  useEffect(() => {
    const handleDocumentClick = (event: MouseEvent) => {
      if (!downloadMenuRef.current) return
      if (downloadMenuRef.current.contains(event.target as Node)) return
      setIsDownloadMenuOpen(false)
    }

    document.addEventListener('mousedown', handleDocumentClick)
    return () => {
      document.removeEventListener('mousedown', handleDocumentClick)
    }
  }, [])

  const scrollToDifferencesWithFilter = (filter: 'all' | 'critical' | 'warning' | 'info' | 'ignored') => {
    setDiffFilter(filter)
    requestAnimationFrame(() => {
      differencesSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    })
  }

  useEffect(() => {
    try {
      const raw = localStorage.getItem(ignoredDifferencesStorageKey(jobId))
      if (!raw) {
        setIgnoredDifferenceIds(new Set())
        return
      }
      const parsed = JSON.parse(raw)
      const ids = Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === 'string' && id.trim().length > 0) : []
      setIgnoredDifferenceIds(new Set(ids))
    } catch {
      setIgnoredDifferenceIds(new Set())
    }
  }, [jobId])

  useEffect(() => {
    if (!report?.differences) return
    const validIds = new Set(report.differences.map((diff) => diff.id))
    const remoteIgnored = Array.isArray(report.ignored_difference_ids) ? report.ignored_difference_ids : null

    setIgnoredDifferenceIds((prev) => {
      const source = remoteIgnored ? new Set(remoteIgnored) : prev
      const next = new Set(Array.from(source).filter((id) => validIds.has(id)))
      try {
        localStorage.setItem(ignoredDifferencesStorageKey(jobId), JSON.stringify(Array.from(next)))
      } catch {
        // Ignore localStorage persistence errors silently.
      }
      return next
    })
  }, [jobId, report?.differences, report?.ignored_difference_ids])

  const persistIgnoredDifferences = useCallback(async (ids: string[]) => {
    try {
      const response = await axios.post(`/api/v1/report/${jobId}/ignore`, {
        ignored_difference_ids: ids,
      })
      const updated = response.data as DiffReport
      setReport(updated)
      const nextIds = Array.isArray(updated.ignored_difference_ids) ? updated.ignored_difference_ids : ids
      setIgnoredDifferenceIds(new Set(nextIds))
      try {
        localStorage.setItem(ignoredDifferencesStorageKey(jobId), JSON.stringify(nextIds))
      } catch {
        // Ignore localStorage persistence errors silently.
      }
    } catch {
      toast.error('Failed to persist ignored differences. Please retry.')
    }
  }, [jobId])

  const toggleIgnoreDifference = useCallback((differenceId: string) => {
    setIgnoredDifferenceIds((prev) => {
      const next = new Set(prev)
      if (next.has(differenceId)) {
        next.delete(differenceId)
      } else {
        next.add(differenceId)
      }
      try {
        localStorage.setItem(ignoredDifferencesStorageKey(jobId), JSON.stringify(Array.from(next)))
      } catch {
        // Ignore localStorage persistence errors silently.
      }
      void persistIgnoredDifferences(Array.from(next))
      return next
    })
  }, [jobId, persistIgnoredDifferences])

  // Compute pixel difference between two images
  const computeDifference = useCallback((
    figmaUrl: string,
    websiteUrl: string,
    threshold: number,
    heightMode: DifferenceHeightMode,
    target: 'website' | 'app',
  ) => {
    if (!canvasRef.current) return
    
    setDiffLoading(true)
    
    const canvas = canvasRef.current
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    
    const img1 = new Image()
    const img2 = new Image()
    img1.crossOrigin = 'anonymous'
    img2.crossOrigin = 'anonymous'
    
    let loaded = 0
    
    const onBothLoaded = () => {
      loaded++
      if (loaded < 2) return
      
      const normalizeWebsiteWidth = target === 'website'
      const comparedWebsiteWidth = normalizeWebsiteWidth ? img1.width : img2.width
      const comparedWebsiteHeight = normalizeWebsiteWidth
        ? Math.max(1, Math.round(img2.height * (img1.width / img2.width)))
        : img2.height
      const targetWidth = normalizeWebsiteWidth
        ? img1.width
        : Math.max(img1.width, img2.width)
      const targetHeight = heightMode === 'expected'
        ? comparedWebsiteHeight
        : Math.max(img1.height, comparedWebsiteHeight)

      if (targetWidth <= 0 || targetHeight <= 0) {
        console.error('Invalid image dimensions for diff comparison', {
          img1: { width: img1.width, height: img1.height },
          img2: { width: img2.width, height: img2.height }
        })
        setDiffLoading(false)
        return
      }

      canvas.width = targetWidth
      canvas.height = targetHeight
      
      // Normalize threshold to [0,1] and then to 0-255 channel distance
      const t = Math.max(0, Math.min(1, threshold / 100))
      const thresholdValue = Math.floor(t * 255)

      const tempCanvas1 = document.createElement('canvas')
      const tempCanvas2 = document.createElement('canvas')
      tempCanvas1.width = targetWidth
      tempCanvas1.height = targetHeight
      tempCanvas2.width = targetWidth
      tempCanvas2.height = targetHeight
      
      const tempCtx1 = tempCanvas1.getContext('2d')
      const tempCtx2 = tempCanvas2.getContext('2d')
      
      if (!tempCtx1 || !tempCtx2) return

      tempCtx1.drawImage(img1, 0, 0)
      if (normalizeWebsiteWidth) {
        tempCtx2.imageSmoothingEnabled = true
        tempCtx2.imageSmoothingQuality = 'high'
        tempCtx2.drawImage(img2, 0, 0, comparedWebsiteWidth, comparedWebsiteHeight)
      } else {
        tempCtx2.drawImage(img2, 0, 0)
      }

      // Get image data
      const data1 = tempCtx1.getImageData(0, 0, targetWidth, targetHeight)
      const data2 = tempCtx2.getImageData(0, 0, targetWidth, targetHeight)
      const diffData = ctx.createImageData(targetWidth, targetHeight)

      for (let i = 0; i < data1.data.length; i += 4) {
        const pixelIndex = i / 4
        const x = pixelIndex % targetWidth
        const y = Math.floor(pixelIndex / targetWidth)
        const isInFigma = x < img1.width && y < img1.height
        const isInWebsite = x < comparedWebsiteWidth && y < comparedWebsiteHeight

        if (!isInFigma || !isInWebsite) {
          const isFigmaOnly = isInFigma && !isInWebsite
          const isWebsiteOnly = isInWebsite && !isInFigma

          diffData.data[i] = isFigmaOnly ? 255 : 0
          diffData.data[i + 1] = 0
          diffData.data[i + 2] = isWebsiteOnly ? 255 : 0
          diffData.data[i + 3] = isFigmaOnly || isWebsiteOnly ? 255 : 0
          continue
        }

        const r1 = data1.data[i]
        const g1 = data1.data[i + 1]
        const b1 = data1.data[i + 2]

        const r2 = data2.data[i]
        const g2 = data2.data[i + 1]
        const b2 = data2.data[i + 2]

        const isSame =
          Math.abs(r1 - r2) < thresholdValue &&
          Math.abs(g1 - g2) < thresholdValue &&
          Math.abs(b1 - b2) < thresholdValue

        if (isSame) {
          // ✅ Match = white
          diffData.data[i] = 255
          diffData.data[i + 1] = 255
          diffData.data[i + 2] = 255
          diffData.data[i + 3] = 255
        } else {
          const figmaBrightness = r1 + g1 + b1
          const websiteBrightness = r2 + g2 + b2

          if (figmaBrightness > websiteBrightness) {
            // 🔴 Figma (red)
            
            diffData.data[i] = 0
            diffData.data[i + 1] = 0
            diffData.data[i + 2] = 255
            diffData.data[i + 3] = 255
          } else {
            // 🔵 Website (blue)
            diffData.data[i] = 255
            diffData.data[i + 1] = 0
            diffData.data[i + 2] = 0
            diffData.data[i + 3] = 255
          }
        }
      }
      
      ctx.putImageData(diffData, 0, 0)
      setDiffLoading(false)
    }
    
    img1.onload = onBothLoaded
    img2.onload = onBothLoaded
    img1.onerror = () => setDiffLoading(false)
    img2.onerror = () => setDiffLoading(false)
    
    img1.src = figmaUrl
    img2.src = websiteUrl
  }, [])

  // Compute difference when view mode changes to 'difference' or threshold changes
  useEffect(() => {
    if (viewMode === 'difference' && report?.figma_screenshot_url && report?.website_screenshot_url) {
      computeDifference(
        report.figma_screenshot_url,
        report.website_screenshot_url,
        diffThreshold,
        activeReportViewDefaults.difference_height_mode,
        implementationTarget,
      )
    }
  }, [
    viewMode,
    diffThreshold,
    report?.figma_screenshot_url,
    report?.website_screenshot_url,
    activeReportViewDefaults.difference_height_mode,
    implementationTarget,
    computeDifference,
  ])

  useEffect(() => {
    const figmaSrc = report?.figma_screenshot_url
    const websiteSrc = report?.website_screenshot_url

    if (!figmaSrc || !websiteSrc || figmaImageError || websiteImageError) {
      setVisualModeLoading(false)
      return
    }

    if (viewMode === 'difference') {
      setVisualModeLoading(false)
      return
    }

    let cancelled = false

    const prepareVisualMode = async () => {
      setVisualModeLoading(true)
      try {
        await Promise.all([preloadImage(figmaSrc), preloadImage(websiteSrc)])
      } catch {
        // Let existing image error handlers surface fallback UI.
      } finally {
        if (!cancelled) {
          setVisualModeLoading(false)
        }
      }
    }

    void prepareVisualMode()

    return () => {
      cancelled = true
    }
  }, [
    viewMode,
    report?.figma_screenshot_url,
    report?.website_screenshot_url,
    figmaImageError,
    websiteImageError,
    preloadImage,
  ])

  // Smooth progress animation - interpolate between actual progress values
  useEffect(() => {
    if (displayProgress < progress) {
      const diff = progress - displayProgress
      const step = Math.max(1, Math.ceil(diff / 10))  // Animate in steps
      const timer = setTimeout(() => {
        setDisplayProgress(prev => Math.min(prev + step, progress))
      }, 50)  // 50ms intervals for smooth animation
      return () => clearTimeout(timer)
    }
  }, [progress, displayProgress])

  useEffect(() => {
    if (progressPollingStopped) return
    let progressInterval: ReturnType<typeof setInterval>
    let reportFetched = false  // Prevent multiple fetches/toasts

    const fetchReport = async (isHistorical: boolean): Promise<'ok' | 'pending' | 'error'> => {
      try {
        if (isCancelling) return 'pending'
        const response = await axios.get(`/api/v1/report/${jobId}`)
        
        // Only process if we got a complete report (status 200)
        console.log('Report response:', response.data)
        console.log('Summary:', response.data.summary)
        
        setReport(response.data)
        setLoading(false)

        if (isCancelledState(response.data?.status, response.data?.message, response.data?.error)) {
          setProgressPollingStopped(true)
          routeToNotFound()
          return 'error'
        }

        if (response.data.status === 'failed') {
          setProgressPollingStopped(true)
          const errorMsg = response.data.error || 'Comparison failed'
          setError(errorMsg)
          try {
            await refreshUser()
          } catch {
            // Ignore refresh errors after failed comparison.
          }
          
          // Show toast only once - error is already displayed on the page
          // No toast needed here as the error page provides full details
        } else if (!isHistorical && !toastShown) {
          if (retryFormData?.websiteUrl) {
            persistWebsiteUrlHistory(retryFormData.websiteUrl)
          }
          if (user?.id && retryFormData) {
            saveCompletedPrivateLogin(user.id, retryFormData)
          }
          // Only show toast for new comparisons, not historical ones, and only once
          setToastShown(true)
          trackEvent('comparison_complete', {
            implementation_target: retryFormData?.implementationTarget || 'website',
            implementation_source: retryFormData?.implementationSource || 'website_url',
          })
          toast.success('Comparison completed successfully!')
          // Refresh user data to update comparison count
          refreshUser()
        }
        return 'ok'
      } catch (err: any) {
        if (err?.response?.status === 404) {
          routeToNotFound()
          return 'error'
        }
        if (err.response?.status === 202) {
          // Still processing - this shouldn't happen since we only call after progress shows complete
          console.log('Unexpected 202 response when fetching report')
          reportFetched = false  // Allow retry
          return 'pending'
        }
        try {
          const progressResponse = await axios.get(`/api/v1/progress/${jobId}`)
          if (progressResponse?.data?.status === 'failed') {
            const failedMessage = stripComparisonFailedPrefix(progressResponse.data.message || 'Comparison failed')
            setError(failedMessage || 'Comparison failed')
            setLoading(false)
            try {
              await refreshUser()
            } catch {
              // Ignore refresh errors after failed comparison.
            }
            return 'error'
          }
        } catch {
          // Ignore progress fallback errors and continue with generic handling.
        }
        console.error('Error fetching report:', err)
        const fallbackDetail = err?.response?.data?.detail
        setError(fallbackDetail || 'Failed to load report')
        setLoading(false)
        return 'error'
      }
    }

    const fetchProgress = async () => {
      if (isCancelling) return
      try {
        const response = await axios.get(`/api/v1/progress/${jobId}`)
        setProgress(response.data.progress || 0)
        setProgressMessage(response.data.message || 'Processing...')
        setCurrentStep(response.data.current_step || '')
        console.log('Progress update:', response.data.status, response.data.progress + '%', response.data.message)

        if (isCancelledState(response.data?.status, response.data?.message)) {
          clearInterval(progressInterval)
          setProgressPollingStopped(true)
          routeToNotFound()
          return
        }

        if (response.data.status === 'failed' && !reportFetched) {
          reportFetched = true
          clearInterval(progressInterval)
          setProgressPollingStopped(true)
          const failedMessage = stripComparisonFailedPrefix(response.data.message || 'Comparison failed')
          setError(failedMessage || 'Comparison failed')
          setLoading(false)
          try {
            await refreshUser()
          } catch {
            // Ignore refresh errors after failed comparison.
          }
          return
        }

        if (response.data.status === 'completed' && !reportFetched) {
          if (isComparingStepsRoute) {
            reportFetched = true
            clearInterval(progressInterval)
            navigate(`/result/${jobId}`, { replace: true, state: { fromHistory: false } })
            return
          }

          reportFetched = true
          const reportResult = await fetchReport(false)

          if (reportResult === 'ok' || reportResult === 'error') {
            clearInterval(progressInterval)
            setProgressPollingStopped(true)
            return
          }

          // Report endpoint can briefly return 202 right after progress flips to completed.
          // Keep polling until report is finalized.
          reportFetched = false
          setProgressMessage('Finalizing report...')
          setCurrentStep('report finalization')
        }
      } catch (err: any) {
        console.error('Error fetching progress:', err)
        clearInterval(progressInterval)
        if (err?.response?.status === 404) {
          setProgressPollingStopped(true)
          routeToNotFound()
          return
        }
        // For direct URL access or history items without progress info, try report endpoint directly
        const reportResult = await fetchReport(true)
        if (reportResult !== 'ok') {
          if (reportResult === 'error') {
            setProgressPollingStopped(true)
          }
          setError((prev) => prev || `Failed to fetch progress: ${err.message}`)
          setLoading(false)
        }
      }
    }

    // If from history, try to fetch report directly first
    if (fromHistory) {
      setProgress(100)
      fetchReport(true)
    } else {
      // Poll for progress only - report will be fetched when progress shows completion
      progressInterval = setInterval(fetchProgress, 1000)
      // Initial fetch
      fetchProgress()
    }

    return () => {
      clearInterval(progressInterval)
    }
  }, [jobId, isComparingStepsRoute, isCancelling, navigate, refreshUser, isCancelledState, routeToNotFound, retryFormData, progressPollingStopped, user?.id])

  useEffect(() => {
    const visualPending = Boolean(report?.visual_processing) && report?.visual_status === 'processing'
    const previewPending = Boolean(report?.issue_preview_processing) && report?.issue_preview_status === 'processing'
    if (!visualPending && !previewPending) return

    let cancelled = false
    const startedAt = Date.now()
    let timeoutId: number | undefined

    const getNextDelayMs = (): number => {
      if (document.hidden) return 12000
      const elapsedMs = Date.now() - startedAt
      return elapsedMs < 20000 ? 3000 : 5000
    }

    const pollVisualStatus = async (): Promise<void> => {
      try {
        const response = await axios.get(`/api/v1/report/${jobId}`)
        if (cancelled) return

        const latest = response.data as DiffReport
        setReport(latest)

        const latestVisualPending = Boolean(latest.visual_processing) && latest.visual_status === 'processing'
        const latestPreviewPending = Boolean(latest.issue_preview_processing) && latest.issue_preview_status === 'processing'
        if (!latestVisualPending && !latestPreviewPending) {
          return
        }
      } catch {
        // Ignore transient polling errors; next tick will retry.
      }

      if (cancelled) return
      timeoutId = window.setTimeout(() => {
        void pollVisualStatus()
      }, getNextDelayMs())
    }

    void pollVisualStatus()

    return () => {
      cancelled = true
      if (timeoutId) {
        clearTimeout(timeoutId)
      }
    }
  }, [jobId, report?.visual_processing, report?.visual_status, report?.issue_preview_processing, report?.issue_preview_status])

  const stage0ReasonCode = report?.early_exit_reason?.code

  useEffect(() => {
    if (!reportViewDefaultsLoaded) return
    const applicationKey = `${jobId}:${implementationTarget}`
    if (appliedReportViewDefaultRef.current === applicationKey) return
    appliedReportViewDefaultRef.current = applicationKey
    setViewMode(activeReportViewDefaults.default_view)
  }, [activeReportViewDefaults.default_view, implementationTarget, jobId, reportViewDefaultsLoaded])

  const targetLabel = implementationTarget === 'app' ? 'App' : 'Website'
  const targetLower = implementationTarget === 'app' ? 'app' : 'website'
  const stage0Signals = (report?.decision_trace as any)?.signals || {}
  const stage0Trace = (report?.decision_trace as any) || {}
  const stage0VisualScore = Number(stage0Signals?.visual_signal)
  const hasAppVisualStage0Match = implementationTarget === 'app' && Number.isFinite(stage0VisualScore) && stage0VisualScore >= 0.40
  const rawEarlyExit = report?.report_mode === 'early_exit' || stage0ReasonCode === 'FULLY_MISMATCHED'
  const isEarlyExit = rawEarlyExit && implementationTarget !== 'app' && !hasAppVisualStage0Match
  const appStage0ReasonCode = String(stage0Trace?.reason_code || '').toUpperCase()
  const appStage0ShouldEarlyExit = stage0Trace?.should_early_exit === true
  const hasAppStage0Mismatch = implementationTarget === 'app' && !isEarlyExit && (
    (report?.stage_0_basic_match === false && !hasAppVisualStage0Match) ||
    appStage0ReasonCode === 'FULLY_MISMATCHED' ||
    appStage0ShouldEarlyExit
  ) && !hasAppVisualStage0Match
  const hasStage0LowConfidence = implementationTarget !== 'app' && !isEarlyExit && report?.stage_0_basic_match === false
  const stage0LayoutScore = Number(stage0Signals?.layout_signal)
  const stage0TextOverlapScore = Number(stage0Signals?.text_overlap_signal)
  const stage0MatchedRatioScore = Number(stage0Signals?.matched_ratio_signal)
  const stage0Confidence = String(stage0Trace?.confidence || '').toLowerCase()
  const reportDifferences = report?.differences || []
  const visibleReportDifferences = hasAppVisualStage0Match
    ? reportDifferences.filter((diff) => diff.element_name !== 'Global UI Match Gate')
    : reportDifferences
  const currentActiveDifferenceCount = visibleReportDifferences.filter((diff) => !ignoredDifferenceIds.has(diff.id)).length
  const hasDifferences = currentActiveDifferenceCount > 0
  const hasDeveloperViewContent = visibleReportDifferences.length > 0
  const canDownloadCsv = hasDifferences

  const shouldShowVisualModeLoader =
    visualModeLoading &&
    viewMode !== 'difference' &&
    Boolean(report?.figma_screenshot_url) &&
    Boolean(report?.website_screenshot_url) &&
    !figmaImageError &&
    !websiteImageError

  const downloadReport = () => {
    if (report?.report_html_url) {
      window.open(report.report_html_url, '_blank')
      return
    }

    toast.info('HTML report is not available for this comparison.')
  }

  const downloadCSV = () => {
    if (!report) {
      toast.info('Report is not available to export yet.')
      return
    }

    const exportableDifferences = report.differences.filter((diff) => !ignoredDifferenceIds.has(diff.id))
    if (!exportableDifferences.length) {
      toast.info('No differences available to export.')
      return
    }

    const header = ['SL', 'Severity', 'Type', 'Description', 'Selector', 'Figma Value', `${targetLabel} Value`]
    const rows = exportableDifferences.map((diff, index) => [
      String(index + 1),
      diff.severity || '',
      diff.type || '',
      diff.description || '',
      diff.element_selector || '',
      stringifyCsvValue(diff.figma_value),
      stringifyCsvValue(diff.website_value)
    ])
    const csvContent = [header, ...rows]
      .map((row) => row.map((cell) => escapeCsvCell(cell)).join(','))
      .join('\n')

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' })
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.setAttribute('download', `comparison-report-${report.job_id}.csv`)
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    toast.success('CSV downloaded successfully!')
  }

  const downloadPDF = async () => {
    try {
      toast.info('Generating PDF report...')
      const response = await axios.get(`/api/v1/report/${jobId}/pdf`, {
        responseType: 'blob',
        headers: {
          'Accept': 'application/pdf'
        }
      })
      
      // Extract filename from Content-Disposition header if available
      const contentDisposition = response.headers['content-disposition']
      let filename = `Pixel Perfect UI-Comparison#${jobId.slice(0, 8)}.pdf`
      
      if (contentDisposition) {
        // Try multiple patterns to handle different header formats
        // Pattern 1: filename="value"
        let filenameMatch = contentDisposition.match(/filename="([^"]+)"/)
        if (!filenameMatch) {
          // Pattern 2: filename=value (without quotes, up to semicolon or end)
          filenameMatch = contentDisposition.match(/filename=([^;]+)/)
        }
        if (filenameMatch && filenameMatch[1]) {
          // Clean the filename: trim whitespace, remove quotes, and remove trailing underscores
          filename = filenameMatch[1].trim().replace(/^["']|["']$/g, '').replace(/_+$/, '')
        }
      }
      
      // Create download link
      const url = window.URL.createObjectURL(new Blob([response.data]))
      const link = document.createElement('a')
      link.href = url
      link.setAttribute('download', filename)
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.URL.revokeObjectURL(url)
      
      toast.success('PDF downloaded successfully!')
    } catch (err) {
      toast.error('Failed to download PDF report')
      console.error('PDF download error:', err)
    }
  }

  const retryComparisonWithSelector = async (selector: string) => {
    const normalizedSelector = selector.trim()
    if (!normalizedSelector) return

    try {
      const liveSelectionResponse = await axios.post(`/api/v1/job/${jobId}/selector`, {
        selector: normalizedSelector,
      })
      if (liveSelectionResponse?.data?.ok) {
        setRetryingSelector(null)
        setError(null)
        setLoading(true)
        setProgressMessage(`Step 2 of 4: Selector received, continuing ${targetLower} capture...`)
        setCurrentStep(`${targetLower} capture`)
        toast.success('Selector accepted. Continuing without restarting.')
        return
      }
    } catch (err: any) {
      const status = err?.response?.status
      const detail = err?.response?.data?.detail
      const detailCode = String(detail?.code || '').toUpperCase()

      if (status === 400) {
        const message = detail?.message || 'Selected selector is invalid for the current request.'
        setLoading(false)
        setError(message)
        toast.error(message)
        return
      }

      if (status !== 409) {
        const message = detail?.message || 'Failed to submit selector to the running job.'
        setLoading(false)
        setError(message)
        toast.error(message)
        return
      }

      if (detailCode === 'SELECTION_WINDOW_EXPIRED') {
        toast.info('Selection window expired. Starting a fresh retry...')
      }
    }

    if (!retryFormData) {
      const payload: SelectorSuggestionPayload = { selector: normalizedSelector, autoRetry: true }
      localStorage.setItem(COMPONENT_SELECTOR_SUGGESTION_KEY, JSON.stringify(payload))
      toast.info('Selector selected. Opening form to retry.')
      onBack()
      return
    }

    if (!retryFormData.figmaUrl || !retryFormData.websiteUrl) {
      toast.error('Missing comparison inputs. Please retry from input form.')
      onBack()
      return
    }

    setRetryingSelector(normalizedSelector)
    setError(null)
    setProgress(5)
    setDisplayProgress(5)
    setCurrentStep('retrying')
    setProgressMessage('Step 1 of 4: Retrying with selected selector...')
    setLoading(true)
    try {
      let accessToken = retryFormData.figmaToken || ''
      try {
        const tokenResponse = await axios.get('/api/v1/oauth/token')
        const oauthToken = tokenResponse?.data?.access_token
        if (typeof oauthToken === 'string' && oauthToken.trim()) {
          accessToken = oauthToken.trim()
        }
      } catch {
        // Keep existing token fallback.
      }

      if (!accessToken) {
        toast.error('No Figma token found for auto-retry. Please retry from input form.')
        onBack()
        return
      }

      const viewportWidth = Number.parseInt(retryFormData.viewportWidth || '1440', 10)
      const viewportHeight = Number.parseInt(retryFormData.viewportHeight || '1024', 10)
      const safeWidth = Number.isFinite(viewportWidth) ? viewportWidth : 1440
      const safeHeight = Number.isFinite(viewportHeight) ? viewportHeight : 1024
      const normalizedLoginScript = (retryFormData.loginScript || '').trim()
      let googleProfileId: string | null = null

      if (retryFormData.privateLoginEnabled && retryFormData.privateLoginType === 'google') {
        if (!retryFormData.googleProfileId) {
          toast.error('The saved Google session is unavailable. Continue from the form to set it up again.')
          onBack()
          return
        }
        const prepareResponse = await axios.post(`/api/v1/google-profiles/${retryFormData.googleProfileId}/prepare`, {
          target_url: retryFormData.websiteUrl,
          ...(retryFormData.googleEmail && retryFormData.googlePassword
            ? {
              credentials: {
                email: retryFormData.googleEmail,
                password: retryFormData.googlePassword,
              },
            }
            : {}),
        })
        if (prepareResponse.data.action_required || !prepareResponse.data.ready) {
          const payload: SelectorSuggestionPayload = { selector: normalizedSelector, autoRetry: false }
          localStorage.setItem(COMPONENT_SELECTOR_SUGGESTION_KEY, JSON.stringify(payload))
          toast.info(prepareResponse.data.message || 'The Google session needs setup before retrying. Returning to the form safely.')
          onBack()
          return
        }
        googleProfileId = retryFormData.googleProfileId
      }

      const response = await axios.post('/api/v1/compare', {
        figma_input: {
          type: 'url',
          value: retryFormData.figmaUrl,
          access_token: accessToken,
          ...(retryFormData.figmaNodeId ? { node_id: retryFormData.figmaNodeId } : {}),
        },
        website_input: {
          type: 'url',
          value: retryFormData.websiteUrl,
        },
        implementation_target: retryFormData.implementationTarget || 'website',
        implementation_source: retryFormData.implementationSource || 'website_url',
        options: {
          viewport: {
            width: safeWidth,
            height: safeHeight,
          },
          comparison_mode: retryFormData.comparisonMode || 'hybrid',
          tolerance: {
            color: 5,
            spacing: 2,
            dimension: 2,
          },
          include_screenshots: true,
          generate_html_report: true,
          force_refresh: false,
          login_script: googleProfileId ? null : (normalizedLoginScript || null),
          google_profile_id: googleProfileId,
          screenshot_mode: 'component',
          component_selector: normalizedSelector,
        },
      })

      const nextJobId = response?.data?.job_id
      if (!nextJobId || typeof nextJobId !== 'string') {
        throw new Error('Invalid retry response')
      }

      toast.success('Retry started with selected selector.')
      navigate(`/comparing-steps/${nextJobId}`, { state: { fromHistory: false } })
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Failed to retry comparison with selected selector.'
      setLoading(false)
      setError(message)
      toast.error(message)
    } finally {
      setRetryingSelector(null)
    }
  }

  const liveSelectorOptions = extractSelectorOptions(progressMessage)
  const showLiveSelectorPicker = loading && liveSelectorOptions.length > 0 && currentStep === 'selector selection'

  if (loading) {
    return (
      <div className="max-w-4xl mx-auto">
        <div className="card text-center py-12">
          {/* Animated Logo */}
          <div className="relative inline-block mb-6">
            <div className="absolute inset-0 bg-primary-400 rounded-full blur-xl opacity-30 animate-pulse" />
            <Loader2 className="w-16 h-16 text-primary-600 animate-spin relative" />
          </div>
          
          <h2 className="text-2xl font-bold text-gray-900 mb-2">
            Processing Comparison...
          </h2>
          
          {/* Current Step Display */}
          <p className="text-gray-600 mb-2">
            {stripSelectorOptionsPayload(progressMessage)}
          </p>
          {currentStep && (
            <p className="text-sm text-primary-600 font-medium mb-4">
              {currentStep}
            </p>
          )}

          {/* Enhanced Progress Bar */}
          <div className="max-w-md mx-auto">
            <div className="w-full bg-gray-100 rounded-full h-4 mb-3 overflow-hidden shadow-inner">
              <div
                className="h-full rounded-full bg-gradient-to-r from-primary-500 via-primary-600 to-violet-600 relative overflow-hidden"
                style={{ 
                  width: `${displayProgress}%`,
                  transition: 'width 0.3s ease-out'
                }}
              >
                {/* Shimmer effect */}
                <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/20 to-transparent animate-shimmer" />
              </div>
            </div>
            <div className="flex justify-between items-center text-sm">
              <span className="text-gray-500">Progress</span>
              <span className="font-semibold text-primary-600">{displayProgress}%</span>
            </div>
          </div>

          {/* Helpful tip */}
          <p className="text-xs text-gray-400 mt-6">
            This may take a minute. Please wait while we analyze your design and {targetLower}.
          </p>

          {showLiveSelectorPicker && (
            <div className="max-w-3xl mx-auto mt-6">
              <p className="text-sm font-semibold text-gray-800 mb-3">
                Multiple components matched. Choose one selector to continue now:
              </p>
              <div className="grid gap-2">
                {liveSelectorOptions.map((selector, idx) => (
                  <button
                    key={`${selector}-${idx}`}
                    type="button"
                    onClick={() => {
                      setRetryingSelector(selector)
                      void retryComparisonWithSelector(selector)
                    }}
                    disabled={Boolean(retryingSelector)}
                    className="w-full text-left px-4 py-2 border border-gray-300 rounded-lg bg-white hover:bg-gray-50 text-sm font-mono text-gray-800"
                    title={selector}
                  >
                    {retryingSelector === selector ? 'Applying selector...' : selector}
                  </button>
                ))}
              </div>
            </div>
          )}

          {isComparingStepsRoute && (
            <div className="mt-5">
              <button
                type="button"
                onClick={() => {
                  setShowStopConfirm(true)
                }}
                disabled={isCancelling}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-rose-200 bg-rose-50 text-rose-700 hover:bg-rose-100 transition-colors disabled:opacity-60"
              >
                {isCancelling ? <Loader2 className="w-4 h-4 animate-spin" /> : <Ban className="w-4 h-4" />}
                {isCancelling ? 'Stopping...' : 'Stop Comparison'}
              </button>
            </div>
          )}

          {showStopConfirm && (
            <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4">
              <div className="w-full max-w-md rounded-xl bg-white shadow-2xl border border-gray-200 p-5 text-left">
                <div className="flex items-start gap-3">
                  <div className="mt-0.5 flex h-9 w-9 items-center justify-center rounded-full bg-rose-100 text-rose-700">
                    <Ban className="w-5 h-5" />
                  </div>
                  <div>
                    <h3 className="text-lg font-semibold text-gray-900">Stop this comparison?</h3>
                    <p className="text-sm text-gray-600 mt-1">
                      Current processing will be cancelled and you will return to home.
                    </p>
                  </div>
                </div>

                <div className="mt-5 flex justify-end gap-2">
                  <button
                    type="button"
                    onClick={() => setShowStopConfirm(false)}
                    disabled={isCancelling}
                    className="px-4 py-2 rounded-lg border border-gray-300 text-gray-700 hover:bg-gray-50 transition-colors disabled:opacity-60"
                  >
                    Continue Comparison
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setShowStopConfirm(false)
                      void stopComparison()
                    }}
                    disabled={isCancelling}
                    className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-rose-600 text-white hover:bg-rose-700 transition-colors disabled:opacity-60"
                  >
                    {isCancelling ? <Loader2 className="w-4 h-4 animate-spin" /> : <Ban className="w-4 h-4" />}
                    {isCancelling ? 'Stopping...' : 'Yes, Stop'}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    )
  }

  if (error || !report) {
    // Parse error for user-friendly display
    const errorMessage = error || 'Failed to load report'
    const normalizedError = errorMessage.toLowerCase()
    const selectorOptions = extractSelectorOptions(errorMessage)
    const isRateLimit = errorMessage.includes('429') || normalizedError.includes('too many requests')
    const isForbidden = errorMessage.includes('403') || normalizedError.includes('forbidden')
    const isAuthError = errorMessage.includes('401') || normalizedError.includes('unauthorized')
    const isMultipleComponentSelectorError =
      selectorOptions.length > 1 ||
      (
        normalizedError.includes('component selector') &&
        normalizedError.includes('multiple') &&
        normalizedError.includes('visible')
      )
    const isComponentSelectorError =
      normalizedError.includes('component selector') &&
      (
        normalizedError.includes('not found') ||
        normalizedError.includes('not visible') ||
        normalizedError.includes('invalid') ||
        normalizedError.includes('multiple')
      )
    const isNotFound = errorMessage.includes('404') || normalizedError.includes('not found')
    const isTimeout = normalizedError.includes('timeout')
    
    let errorTitle = 'Comparison Failed'
    let errorDescription = errorMessage
    let suggestion = ''
    let icon = '❌'
    
    if (isRateLimit) {
      errorTitle = 'Rate Limit Exceeded'
      errorDescription = 'Figma API has temporarily blocked requests due to too many calls.'
      suggestion = "Oops! You've hit the rate limit. Give it a moment and try again soon. For higher limits, consider using OAuth."
      icon = '⏳'
    } else if (isForbidden) {
      errorTitle = 'Access Denied'
      errorDescription = "You don't have permission to access this Figma file."
      suggestion = "Make sure the file is shared with you or is publicly accessible. If using OAuth, try disconnecting and reconnecting to refresh permissions."
      icon = '🚫'
    } else if (isAuthError) {
      errorTitle = 'Authentication Failed'
      errorDescription = 'Your Figma token is invalid or has expired.'
      suggestion = 'Please reconnect with OAuth or generate a new personal access token.'
      icon = '🔑'
    } else if (isMultipleComponentSelectorError) {
      errorTitle = 'Multiple Components Found'
      errorDescription = 'Your selector matched multiple visible components. Choose one selector below, then retry.'
      suggestion = 'Pick the most specific selector button to continue with component screenshot mode.'
      icon = '🧭'
    } else if (isComponentSelectorError) {
      errorTitle = 'Component Selector Not Found'
      errorDescription = 'The provided component selector did not match any visible element on the target page.'
      suggestion = 'Try a more specific selector except css class, confirm the element is visible after page load, then run again.'
      icon = '🎯'
    } else if (isNotFound) {
      errorTitle = 'Design Not Found'
      errorDescription = 'The Figma file or frame could not be found.'
      suggestion = 'Please check your Figma URL and ensure the node ID is correct.'
      icon = '🔍'
    } else if (isTimeout) {
      errorTitle = 'Request Timed Out'
      errorDescription = 'The request took too long to complete.'
      suggestion = `Try with a smaller frame or check if the ${targetLower} is accessible.`
      icon = '⏱️'
    }
    
    return (
      <div className="max-w-4xl mx-auto">
        <div className="card text-center py-12">
          <div className="w-20 h-20 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-6">
            <span className="text-4xl">{icon}</span>
          </div>
          <h2 className="text-2xl font-bold text-gray-900 mb-2">{errorTitle}</h2>
          <p className="text-gray-600 mb-3 max-w-lg mx-auto">{errorDescription}</p>
          {suggestion && (
            <p className="text-sm text-primary-600 mb-6 max-w-lg mx-auto bg-primary-50 px-4 py-2 rounded-lg inline-block">
              💡 {suggestion}
            </p>
          )}
          {selectorOptions.length > 0 && (
            <div className="max-w-3xl mx-auto mb-6">
              <p className="text-sm font-semibold text-gray-800 mb-3">Choose a selector to proceed:</p>
              <div className="grid gap-2">
                {selectorOptions.map((selector, idx) => (
                  <button
                    key={`${selector}-${idx}`}
                    type="button"
                    onClick={() => {
                      void retryComparisonWithSelector(selector)
                    }}
                    disabled={Boolean(retryingSelector)}
                    className="w-full text-left px-4 py-2 border border-gray-300 rounded-lg bg-white hover:bg-gray-50 text-sm font-mono text-gray-800"
                    title={selector}
                  >
                    {retryingSelector === selector ? 'Starting retry...' : selector}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="mt-4">
            <button onClick={onBack} className="btn-primary">
              ← Try Again
            </button>
          </div>
        </div>
      </div>
    )
  }

  // Add safety check for summary
  if (!report.summary || typeof report.summary !== 'object') {
    console.error('Report missing or invalid summary:', {
      report,
      hasSummary: !!report.summary,
      summaryType: typeof report.summary,
      summaryKeys: report.summary ? Object.keys(report.summary) : 'N/A'
    })
    return (
      <div className="max-w-4xl mx-auto">
        <div className="card text-center py-12">
          <AlertCircle className="w-16 h-16 text-red-500 mx-auto mb-4" />
          <h2 className="text-2xl font-bold text-gray-900 mb-2">Invalid Report Data</h2>
          <p className="text-gray-600 mb-6">
            The report data is incomplete or invalid. Check browser console for details.
          </p>
          <pre className="text-xs text-left bg-gray-100 p-4 rounded mt-4 overflow-auto max-h-40">
            {JSON.stringify(report, null, 2)}
          </pre>
          <button onClick={onBack} className="btn-primary mt-4">
            Go Back
          </button>
        </div>
      </div>
    )
  }

  const { summary } = report
  const ignoredDifferences = visibleReportDifferences.filter((diff) => ignoredDifferenceIds.has(diff.id))
  const activeDifferences = visibleReportDifferences.filter((diff) => !ignoredDifferenceIds.has(diff.id))
  const metricsGridClass = ignoredDifferences.length > 0 ? 'grid-cols-2 md:grid-cols-5' : 'grid-cols-2 md:grid-cols-4'

  const countBySeverity = (severity: 'critical' | 'warning' | 'info') =>
    activeDifferences.filter((diff) => String(diff.severity).toLowerCase() === severity).length

  const effectiveSummary = {
    ...summary,
    total_differences: activeDifferences.length,
    critical: countBySeverity('critical'),
    warnings: countBySeverity('warning'),
    info: countBySeverity('info'),
  }

  const inferVisualScore = (): number | null => {
    const stage1 = report.stage_1_detail_score
    if (!Number.isFinite(stage1)) return null

    const tracedVisual = Number((report.decision_trace as any)?.signals?.visual_signal)
    if (Number.isFinite(tracedVisual)) {
      return Math.max(0, Math.min(100, tracedVisual * 100))
    }

    const resolved = (summary.match_score - ((stage1 as number) * 0.70)) / 0.30
    if (!Number.isFinite(resolved)) return null
    return Math.max(0, Math.min(100, resolved))
  }

  const calculateAdjustedMatchScore = (): number => {
    if (report.report_mode === 'early_exit' && !(implementationTarget === 'app' && hasAppVisualStage0Match)) return summary.match_score

    if (implementationTarget === 'app') {
      const visual = inferVisualScore()
      if (Number.isFinite(visual)) return Number((visual as number).toFixed(1))
      return Number(summary.match_score.toFixed(1))
    }

    const penalty = activeDifferences.reduce((acc, diff) => {
      const severity = String(diff.severity).toLowerCase()
      if (severity === 'critical') return acc + 7
      if (severity === 'warning') return acc + 3
      return acc + 1
    }, 0)
    const adjustedDetailScore = Math.max(0, 100 - penalty)

    const visual = inferVisualScore()
    if (Number.isFinite(visual)) {
      return Number(((adjustedDetailScore * 0.70) + ((visual as number) * 0.30)).toFixed(1))
    }

    return Number(adjustedDetailScore.toFixed(1))
  }

  const isScorePending = Boolean(report.visual_processing) || report.visual_status === 'processing'
  const adjustedMatchScore = calculateAdjustedMatchScore()
  const rawMatchScore = Number.isFinite(adjustedMatchScore) ? adjustedMatchScore : 0
  const matchScore = Math.max(0, Math.min(100, rawMatchScore))
  const displayMatchScore = isScorePending ? '--' : String(rawMatchScore)
  const scoreTextClass =
    displayMatchScore.length >= 6
      ? 'text-lg'
      : displayMatchScore.length >= 5
        ? 'text-xl'
        : 'text-2xl'
  const scoreStrokeColor = isScorePending
    ? '#a5b4fc'
    : matchScore >= 80
      ? '#10b981'
      : matchScore >= 60
        ? '#f59e0b'
        : '#ef4444'
  const scoreLabelColor = isScorePending
    ? 'text-indigo-600'
    : matchScore >= 80
      ? 'text-green-600'
      : matchScore >= 60
        ? 'text-amber-600'
        : 'text-red-600'
  const scoreLabel = isScorePending
    ? 'Calculating final score...'
    : matchScore >= 80
      ? 'Excellent Match'
      : matchScore >= 60
        ? 'Good Match'
        : 'Needs Attention'
  const showFinalMetricsLoading = isScorePending

  return (
    <div className="max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <button
          onClick={onBack}
          className="flex items-center gap-2 text-gray-700 hover:text-primary-600 transition-colors"
        >
          <ArrowLeft className="w-5 h-5" />
          New Comparison
        </button>

        <div className="relative" ref={downloadMenuRef}>
          <button
            type="button"
            onClick={() => setIsDownloadMenuOpen((prev) => !prev)}
            className="btn-primary !px-[18px] flex items-center gap-1"
          >
            <Download className="w-4 h-4" />
            Download Report
            <ChevronDown className={`w-4 h-4 transition-transform ${isDownloadMenuOpen ? 'rotate-180' : ''}`} />
          </button>
          {isDownloadMenuOpen && (
            <div className="absolute right-0 mt-2 w-48 rounded-lg border border-gray-200 bg-white shadow-lg z-20 p-1">
              {canDownloadCsv && (
                <button
                  type="button"
                  onClick={() => {
                    setIsDownloadMenuOpen(false)
                    downloadCSV()
                  }}
                  className="w-full text-left px-3 py-2 rounded-md text-sm text-gray-700 hover:bg-gray-100"
                >
                  Download CSV
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setIsDownloadMenuOpen(false)
                  void downloadPDF()
                }}
                className="w-full text-left px-3 py-2 rounded-md text-sm text-gray-700 hover:bg-gray-100"
              >
                Download PDF
              </button>
              <button
                type="button"
                onClick={() => {
                  setIsDownloadMenuOpen(false)
                  downloadReport()
                }}
                className="w-full text-left px-3 py-2 rounded-md text-sm text-gray-700 hover:bg-gray-100"
              >
                Download HTML
              </button>
            </div>
          )}
        </div>
      </div>

      <>
          {/* Redesigned Compact Summary Section */}
          <section className="mb-4">
            <div className="bg-white rounded-xl border border-gray-200 shadow-sm p-6">
              {isEarlyExit && (
                <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3">
                  <p className="text-sm font-semibold text-rose-700">
                    {report.early_exit_reason?.message || `Design appears structurally different from the ${targetLower}`}
                  </p>
                  <p className="text-xs text-rose-600 mt-1">
                    Stage-0 basic match gate failed. Detailed QA checks were skipped to avoid noisy results.
                  </p>
                </div>
              )}
              {hasAppStage0Mismatch && (
                <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 flex gap-3">
                  <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="text-sm font-semibold text-amber-800">
                      Warning: images are not same
                    </p>
                    <p className="text-xs text-amber-700 mt-1">
                      Stage 0 check found that the Figma design and app screenshot do not appear to be the same screen.
                    </p>
                  </div>
                </div>
              )}
              {hasStage0LowConfidence && (
                <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3">
                  <p className="text-sm font-semibold text-amber-700">
                    {report.early_exit_reason?.message || 'Basic match confidence is low, but detailed QA continued'}
                  </p>
                  <p className="text-xs text-amber-700 mt-1">
                    Stage-0 basic evidence gate was not fully met, however layout structure was similar enough to run detailed checks.
                  </p>
                  <p className="text-xs text-amber-700/90 mt-1">
                    Confidence: {stage0Confidence === 'high' ? 'High' : stage0Confidence === 'medium' ? 'Medium' : 'Low'}.
                  </p>
                  <p className="text-xs text-amber-700/90 mt-1">
                    Signals: layout {Number.isFinite(stage0LayoutScore) ? `${Math.round(stage0LayoutScore * 100)}%` : '--'}, text overlap {Number.isFinite(stage0TextOverlapScore) ? `${Math.round(stage0TextOverlapScore * 100)}%` : '--'}, matched text {Number.isFinite(stage0MatchedRatioScore) ? `${Math.round(stage0MatchedRatioScore * 100)}%` : '--'}, visual {Number.isFinite(stage0VisualScore) ? `${Math.round(stage0VisualScore * 100)}%` : '--'}.
                  </p>
                </div>
              )}
              {(report.visual_processing || report.issue_preview_processing) && (
                <div className="mb-4 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm text-indigo-700 flex items-center gap-2">
                  <Loader2 className="w-4 h-4 animate-spin" />
                  {report.visual_processing
                    ? 'Final visual analysis is running in background. The report will auto-update.'
                    : 'Issue evidence previews are generating in background. The report will auto-update.'}
                </div>
              )}
              {report.registration && report.registration.cross_confidence < 0.45 && (
                <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                  <p className="font-medium">Issue locations are approximate for this comparison.</p>
                  <p className="text-xs text-amber-700/90 mt-1">
                    The design and implementation could not be aligned precisely
                    {report.registration.degraded_reason ? ` (${report.registration.degraded_reason})` : ''}
                    , so markers indicate the likely area rather than an exact spot. The differences themselves are unaffected.
                  </p>
                </div>
              )}
              <div className="flex flex-col lg:flex-row lg:items-center gap-6 lg:gap-8">
                {/* Left: Score Widget */}
                <div className="flex items-center gap-4">
                  <div className="relative flex items-center justify-center">
                    {/* Circular Progress */}
                    <svg className="w-24 h-24 -rotate-90" viewBox="0 0 100 100">
                      {/* Background circle */}
                      <circle
                        cx="50"
                        cy="50"
                        r="40"
                        fill="none"
                        stroke="#e5e7eb"
                        strokeWidth="8"
                      />
                      {/* Progress circle */}
                      <circle
                        cx="50"
                        cy="50"
                        r="40"
                        fill="none"
                        stroke={scoreStrokeColor}
                        strokeWidth="8"
                        strokeDasharray={`${2 * Math.PI * 40}`}
                        strokeDashoffset={`${2 * Math.PI * 40 * (1 - (isScorePending ? 0.35 : matchScore / 100))}`}
                        strokeLinecap="round"
                      />
                    </svg>
                    {/* Score Text */}
                    <div className="absolute inset-0 flex flex-col items-center justify-center">
                      {isScorePending ? (
                        <Loader2 className="w-7 h-7 text-indigo-500 animate-spin" />
                      ) : (
                        <span className={`${scoreTextClass} font-semibold text-gray-900 leading-none whitespace-nowrap`}>
                          {displayMatchScore}
                          <span className="text-sm ml-0.5">%</span>
                        </span>
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="text-sm text-gray-500 mb-0.5">Overall Match Score</div>
                    <div className={`text-xs ${scoreLabelColor}`}>{scoreLabel}</div>
                  </div>
                </div>

                {/* Divider */}
                <div className="hidden lg:block h-20 w-px bg-gray-200" />

                {/* Right: Metrics Grid */}
                <div className={`flex-1 grid ${metricsGridClass} gap-4 items-center`}>
                  {/* Total Differences */}
                  <button
                    type="button"
                    onClick={() => {
                      if (!showFinalMetricsLoading) {
                        scrollToDifferencesWithFilter('all')
                      }
                    }}
                    className={`relative flex justify-start w-full rounded-lg px-2 py-1 transition-colors ${showFinalMetricsLoading ? 'cursor-default' : 'cursor-pointer hover:bg-gray-100/70'}`}
                  >
                    <div className="flex items-center gap-2">
                      <div className="flex items-center justify-center gap-1.5">
                        <div className="w-10 h-10 bg-gradient-to-br from-slate-600 to-gray-700 rounded-xl flex items-center justify-center shadow-lg flex-shrink-0">
                          <TrendingUp className="w-6 h-6 text-white" />
                        </div>
                        <div className="text-2xl font-semibold text-gray-900 flex justify-center min-w-[28px]">
                          {showFinalMetricsLoading ? <Loader2 className="w-5 h-5 animate-spin text-indigo-500" /> : effectiveSummary.total_differences}
                        </div>
                        <div className="text-xs text-gray-500 mt-0.5">Total Differences</div>
                      </div>
                    </div>
                  </button>

                  {/* Critical */}
                  <button
                    type="button"
                    onClick={() => {
                      if (!showFinalMetricsLoading) {
                        scrollToDifferencesWithFilter('critical')
                      }
                    }}
                    className={`relative flex justify-center rounded-lg px-2 py-1 border border-red-50 bg-red-50/70 shadow-sm w-full transition-colors ${showFinalMetricsLoading ? 'cursor-default' : 'cursor-pointer hover:bg-red-100/70'}`}
                  >
                    <div className="flex items-center flex-1 gap-2">
                      <div className="w-1 h-10 bg-red-600 rounded-full " />
                      <div className="text-center w-full">
                        <div className="flex items-center justify-center gap-1.5">
                          <AlertCircle className="w-4 h-4 text-red-500" />
                          <span className="text-2xl font-semibold text-gray-900 min-w-[28px] inline-flex justify-center">
                            {showFinalMetricsLoading ? <Loader2 className="w-5 h-5 animate-spin text-indigo-500" /> : effectiveSummary.critical}
                          </span>
                        </div>
                        <div className="text-xs text-gray-500 mt-0.5">Critical</div>
                      </div>
                    </div>
                  </button>

                  {/* Warnings */}
                  <button
                    type="button"
                    onClick={() => {
                      if (!showFinalMetricsLoading) {
                        scrollToDifferencesWithFilter('warning')
                      }
                    }}
                    className={`relative flex justify-center rounded-lg px-2 py-1 border border-amber-50 bg-amber-50/70 shadow-sm w-full transition-colors ${showFinalMetricsLoading ? 'cursor-default' : 'cursor-pointer hover:bg-amber-100/70'}`}
                  >
                    <div className="flex items-center flex-1 gap-2">
                      <div className="w-1 h-10 bg-yellow-500 rounded-full" />
                      <div className="text-center w-full">
                        <div className="flex items-center justify-center gap-1.5">
                          <AlertTriangle className="w-4 h-4 text-amber-500" />
                          <span className="text-2xl font-semibold text-gray-900 min-w-[28px] inline-flex justify-center">
                            {showFinalMetricsLoading ? <Loader2 className="w-5 h-5 animate-spin text-indigo-500" /> : effectiveSummary.warnings}
                          </span>
                        </div>
                        <div className="text-xs text-gray-500 mt-0.5">Warnings</div>
                      </div>
                    </div>
                  </button>

                  {/* Info */}
                  <div className="relative flex justify-center rounded-lg px-2 py-1 border border-blue-50 bg-blue-50/70 shadow-sm">
                    <div className="flex items-center flex-1 gap-2">
                      <div className="w-1 h-10 bg-blue-500 rounded-full" />
                      <div className="text-center w-full">
                        <div className="flex items-center justify-center gap-1.5">
                          <Info className="w-4 h-4 text-blue-500" />
                          <span className="text-2xl font-semibold text-gray-900 min-w-[28px] inline-flex justify-center">
                            {showFinalMetricsLoading ? <Loader2 className="w-5 h-5 animate-spin text-indigo-500" /> : effectiveSummary.info}
                          </span>
                        </div>
                        <div className="text-xs text-gray-500 mt-0.5">Info</div>
                      </div>
                    </div>
                  </div>

                  {ignoredDifferences.length > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        if (!showFinalMetricsLoading) {
                          scrollToDifferencesWithFilter('ignored')
                        }
                      }}
                      className={`relative flex justify-center rounded-lg px-2 py-1 border border-gray-200 bg-gray-50/80 shadow-sm w-full transition-colors ${showFinalMetricsLoading ? 'cursor-default' : 'cursor-pointer hover:bg-gray-100'}`}
                    >
                      <div className="flex items-center flex-1 gap-2">
                        <div className="w-1 h-10 bg-gray-500 rounded-full" />
                        <div className="text-center w-full">
                          <div className="flex items-center justify-center gap-1.5">
                            <Ban className="w-4 h-4 text-gray-500" />
                            <span className="text-2xl font-semibold text-gray-900 min-w-[28px] inline-flex justify-center">
                              {showFinalMetricsLoading ? <Loader2 className="w-5 h-5 animate-spin text-indigo-500" /> : ignoredDifferences.length}
                            </span>
                          </div>
                          <div className="text-xs text-gray-500 mt-0.5">Ignored</div>
                        </div>
                      </div>
                    </button>
                  )}
                </div>
              </div>
            </div>
          </section>

          {/* Visual Comparison */}
          {(report.figma_screenshot_url || report.website_screenshot_url) && (
            <div className="card mb-6">
              <div className="flex items-center justify-between mb-4">
                <h3 className="text-xl font-bold text-gray-900">
                  Visual Comparison
                </h3>
                {report.figma_screenshot_url && report.website_screenshot_url && !figmaImageError && !websiteImageError && (
                  <div className="flex items-center gap-2">
                    <div className="flex bg-gray-100 rounded-lg p-1">
                      {reportViewOrder.map((mode) => (
                        <button
                          key={mode}
                          onClick={() => {
                            setVisualModeLoading(mode !== 'difference')
                            setViewMode(mode)
                          }}
                          className={`px-3 py-1.5 text-sm font-medium rounded-md transition-all flex items-center gap-1 ${
                            viewMode === mode
                              ? 'bg-white text-gray-900 shadow-sm'
                              : 'text-gray-600 hover:text-gray-900'
                          }`}
                        >
                          {mode === 'split' && <SplitSquareHorizontal className="w-3.5 h-3.5" />}
                          {mode === 'overlay' && <Layers className="w-3.5 h-3.5" />}
                          {mode === 'difference' && <Sparkles className="w-3.5 h-3.5" />}
                          {REPORT_VIEW_LABELS[mode]}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
              
              {/* Labels - Always at top for all view modes */}
              {report.figma_screenshot_url && report.website_screenshot_url && !figmaImageError && !websiteImageError && (
                <div className="mb-4">
                  {viewMode === 'overlay' && (
                    <div className="flex justify-center gap-6 text-sm text-gray-600">
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full bg-purple-500"></div>
                        <span>Figma Design (Base)</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full bg-emerald-500"></div>
                        <span>{targetLabel} (Overlay)</span>
                      </div>
                    </div>
                  )}
                  {viewMode === 'difference' && (
                    <div className="flex justify-center gap-6 text-sm text-gray-600">
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full bg-red-500"></div>
                        <span>Only in Figma (Red)</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full bg-blue-500"></div>
                        <span>Only in {targetLabel} (Blue)</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="w-3 h-3 rounded-full bg-white ring-1 ring-gray-600"></div>
                        <span>Matching Areas (white)</span>
                      </div>
                    </div>
                  )}
                </div>
              )}
              
              {shouldShowVisualModeLoader ? (
                <div className="rounded-lg border-2 border-gray-200 bg-gray-50 min-h-[320px] flex flex-col items-center justify-center">
                  <Loader2 className="w-8 h-8 text-indigo-500 animate-spin mb-3" />
                  <span className="text-sm text-gray-600">Preparing visual preview...</span>
                </div>
              ) : report.figma_screenshot_url && report.website_screenshot_url && !figmaImageError && !websiteImageError && viewMode === 'split' ? (
                <div className="space-y-3">
              {/* Instructions */}
              <div className="p-3 bg-gray-50 rounded-lg text-center">
                <p className="text-sm text-gray-600">
                  <span className="font-medium">Drag the divider</span> to compare specific areas
                </p>
              </div>
              
              {/* Position indicator with labels */}
              <div className="flex justify-between text-sm text-gray-500 px-2">
                <span className="text-purple-600 font-medium">← Figma</span>
                <span>Split: {Math.round(splitPosition)}% / {Math.round(100 - splitPosition)}%</span>
                <span className="text-emerald-600 font-medium">{targetLabel} →</span>
              </div>
              
              {/* Split Container */}
              <div 
                ref={splitContainerRef}
                className="rounded-lg overflow-hidden border-2 border-gray-200 relative select-none"
                onMouseDown={() => setIsDragging(true)}
                onMouseUp={() => setIsDragging(false)}
                onMouseLeave={() => setIsDragging(false)}
                onMouseMove={(e) => {
                  if (isDragging && splitContainerRef.current) {
                    const rect = splitContainerRef.current.getBoundingClientRect()
                    const x = e.clientX - rect.left
                    const percentage = Math.max(0, Math.min(100, (x / rect.width) * 100))
                    setSplitPosition(percentage)
                  }
                }}
              >
                {/* Target Image (Right side - base layer, in document flow) */}
                <img
                  ref={websiteImageRef}
                  src={report.website_screenshot_url}
                  alt={targetLabel}
                  className="w-full h-auto block"
                  onError={() => setWebsiteImageError(true)}
                  onLoad={(e) => {
                    const img = e.target as HTMLImageElement
                    setContainerWidth(img.clientWidth)
                  }}
                  draggable={false}
                />
                
                {/* Figma Image (Left side overlay with clip) */}
                <div 
                  className="absolute top-0 left-0 overflow-hidden pointer-events-none"
                  style={{ 
                    width: `${splitPosition}%`, 
                    height: '100%'
                  }}
                >
                  <div style={{ width: containerWidth > 0 ? `${containerWidth}px` : '100%' }}>
                    <img
                      src={report.figma_screenshot_url}
                      alt="Figma Design"
                      className="w-full h-auto block"
                      onError={() => setFigmaImageError(true)}
                      draggable={false}
                    />
                  </div>
                </div>
                
                {/* Divider Line */}
                <div 
                  className="absolute top-0 bottom-0 w-1 bg-white shadow-lg cursor-ew-resize z-10"
                  style={{ left: `${splitPosition}%`, transform: 'translateX(-50%)' }}
                >
                  {/* Divider Handle */}
                  <div className="absolute top-1/2 left-1/2 transform -translate-x-1/2 -translate-y-1/2 w-8 h-8 bg-white rounded-full shadow-lg flex items-center justify-center border-2 border-gray-300">
                    <div className="flex gap-0.5">
                      <div className="w-0.5 h-4 bg-gray-400 rounded"></div>
                      <div className="w-0.5 h-4 bg-gray-400 rounded"></div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          ) : report.figma_screenshot_url && report.website_screenshot_url && !figmaImageError && !websiteImageError && viewMode === 'overlay' ? (
            <div>
              {/* Opacity Slider Control */}
              <div className="mb-4 p-4 bg-gray-50 rounded-lg">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm font-medium text-gray-700">Blend Opacity</span>
                  <span className="text-sm text-gray-500">{overlayOpacity}%</span>
                </div>
                <div className="flex items-center gap-4">
                  <span className="text-xs text-purple-600 font-medium whitespace-nowrap">Figma</span>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={overlayOpacity}
                    onChange={(e) => setOverlayOpacity(Number(e.target.value))}
                    className="w-full h-2 bg-gradient-to-r from-purple-500 to-emerald-500 rounded-lg appearance-none cursor-pointer slider-thumb"
                  />
                  <span className="text-xs text-emerald-600 font-medium whitespace-nowrap">{targetLabel}</span>
                </div>
                <p className="text-xs text-gray-400 mt-2 text-center">
                  Drag the slider to blend between Figma design and {targetLower} screenshot
                </p>
              </div>
              
              {/* Overlay Container */}
              <div className="rounded-lg overflow-hidden border-2 border-gray-200 relative">
                {/* Base Layer - Figma Design */}
                <img
                  src={report.figma_screenshot_url}
                  alt="Figma Design"
                  className="w-full h-auto"
                  onError={() => setFigmaImageError(true)}
                />
                {/* Overlay Layer - Target */}
                <img
                  src={report.website_screenshot_url}
                  alt={targetLabel}
                  // className="absolute top-0 left-0 w-full h-full object-cover object-top"
                  className="absolute top-0 left-0 w-full h-auto object-top"
                  style={{ opacity: overlayOpacity / 100 }}
                  onError={() => setWebsiteImageError(true)}
                />
              </div>
            </div>
          ) : report.figma_screenshot_url && report.website_screenshot_url && !figmaImageError && !websiteImageError && viewMode === 'difference' ? (
            <div>
              {/* Threshold Control */}
              <div className="mb-4 p-4 bg-gray-50 rounded-lg">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-sm font-medium text-gray-700">Sensitivity Threshold</span>
                  <span className="text-sm text-gray-500">{diffThreshold}</span>
                </div>
                <div className="flex items-center gap-4">
                  <span className="text-xs text-gray-500 font-medium whitespace-nowrap">Low</span>
                  <input
                    type="range"
                    min="1"
                    max="100"
                    value={diffThreshold}
                    onChange={(e) => setDiffThreshold(Number(e.target.value))}
                    className="w-full h-2 bg-gradient-to-r from-green-400 to-red-500 rounded-lg appearance-none cursor-pointer slider-thumb"
                  />
                  <span className="text-xs text-gray-500 font-medium whitespace-nowrap">High</span>
                </div>
                <p className="text-xs text-gray-400 mt-2 text-center">
                  Lower values detect more subtle differences, higher values show only major changes
                </p>
              </div>
              
              {/* Difference Canvas Container */}
              <div className="rounded-lg overflow-hidden border-2 border-gray-200 bg-gray-900">
                <canvas
                  ref={canvasRef}
                  className="w-full h-auto"
                  style={{display: diffLoading ? 'none' : 'block'}}
                />
                {diffLoading && (
                  <div className="flex flex-col items-center justify-center py-20">
                    <Loader2 className="w-8 h-8 text-white animate-spin mb-3" />
                    <span className="text-white text-sm">Computing differences...</span>
                  </div>
                )}
              </div>
            </div>
          ) : (viewMode === 'sideBySide' || figmaImageError || websiteImageError) ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="rounded-lg overflow-hidden border-2 border-gray-200">
                <div className="bg-gradient-to-r from-purple-500 to-pink-500 px-4 py-2">
                  <span className="text-sm font-medium text-white">Figma Design</span>
                </div>
                {report.figma_screenshot_url && !figmaImageError ? (
                  <img 
                    src={report.figma_screenshot_url} 
                    alt="Figma Design" 
                    className="w-full h-auto"
                    onError={() => setFigmaImageError(true)}
                  />
                ) : (
                  <div className="flex flex-col items-center justify-center h-64 bg-gray-50">
                    <ImageOff className="w-12 h-12 text-gray-300 mb-2" />
                    <span className="text-gray-400">
                      {figmaImageError ? 'Failed to load image' : 'No screenshot available'}
                    </span>
                  </div>
                )}
              </div>
              <div className="rounded-lg overflow-hidden border-2 border-gray-200">
                <div className="bg-gradient-to-r from-emerald-500 to-teal-500 px-4 py-2">
                  <span className="text-sm font-medium text-white">{targetLabel}</span>
                </div>
                {report.website_screenshot_url && !websiteImageError ? (
                  <img 
                    src={report.website_screenshot_url} 
                    alt={targetLabel}
                    className="w-full h-auto"
                    onError={() => setWebsiteImageError(true)}
                  />
                ) : (
                  <div className="flex flex-col items-center justify-center h-64 bg-gray-50">
                    <ImageOff className="w-12 h-12 text-gray-300 mb-2" />
                    <span className="text-gray-400">
                      {websiteImageError ? 'Failed to load image' : 'No screenshot available'}
                    </span>
                  </div>
                )}
              </div>
            </div>
          ) : null}
            </div>
          )}

          {!isEarlyExit && hasDeveloperViewContent ? (
            <>
              {/* Differences List */}
              <div ref={differencesSectionRef} id="detected-differences">
                <DiffViewer
                  differences={visibleReportDifferences}
                  activeFilter={diffFilter}
                  onFilterChange={setDiffFilter}
                  ignoredDifferenceIds={ignoredDifferenceIds}
                  onToggleIgnore={toggleIgnoreDifference}
                  targetLabel={targetLabel}
                  registrationNote={report.registration?.degraded_reason ?? null}
                />
              </div>
            </>
          ) : null}
        </>
      
    </div>
  )
}
