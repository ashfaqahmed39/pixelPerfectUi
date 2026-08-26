const CONSENT_STORAGE_KEY = 'pixel_perfect_analytics_consent'
const measurementId = import.meta.env.VITE_GA_MEASUREMENT_ID?.trim()
const ahrefsAnalyticsKey = 'xf7kztMmqvHWhDUamEdHVQ'

type AnalyticsConsent = 'granted' | 'denied'
type EventParameters = Record<string, string | number | boolean | undefined>

declare global {
  interface Window {
    dataLayer?: unknown[]
    gtag?: (...args: unknown[]) => void
  }
}

export function getAnalyticsConsent(): AnalyticsConsent | null {
  try {
    const consent = localStorage.getItem(CONSENT_STORAGE_KEY)
    return consent === 'granted' || consent === 'denied' ? consent : null
  } catch {
    return null
  }
}

export function setAnalyticsConsent(consent: AnalyticsConsent) {
  try {
    localStorage.setItem(CONSENT_STORAGE_KEY, consent)
  } catch {
    // Consent still applies for this page when storage is unavailable.
  }
  if (consent === 'granted') initializeGoogleAnalytics()
}

export function initializeGoogleAnalytics() {
  if (typeof document === 'undefined') return

  if (measurementId && !window.gtag) {
    window.dataLayer = window.dataLayer || []
    window.gtag = (...args: unknown[]) => window.dataLayer?.push(args)
    window.gtag('consent', 'default', {
      analytics_storage: 'granted',
      ad_storage: 'denied',
      ad_user_data: 'denied',
      ad_personalization: 'denied',
    })
    window.gtag('js', new Date())
    window.gtag('config', measurementId, {
      anonymize_ip: true,
      allow_google_signals: false,
    })

    const script = document.createElement('script')
    script.async = true
    script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(measurementId)}`
    document.head.appendChild(script)
  }

  if (!document.querySelector('script[data-pixel-perfect-ahrefs]')) {
    const ahrefsScript = document.createElement('script')
    ahrefsScript.async = true
    ahrefsScript.src = 'https://analytics.ahrefs.com/analytics.js'
    ahrefsScript.dataset.key = ahrefsAnalyticsKey
    ahrefsScript.dataset.pixelPerfectAhrefs = 'true'
    document.head.appendChild(ahrefsScript)
  }
}

export function trackEvent(name: string, parameters: EventParameters = {}) {
  if (getAnalyticsConsent() !== 'granted') return
  initializeGoogleAnalytics()
  window.gtag?.('event', name, parameters)
}

export function trackCtaClick(location: string, destination: string) {
  trackEvent('cta_click', { location, destination })
}

export const analyticsConfigured = Boolean(measurementId || ahrefsAnalyticsKey)
