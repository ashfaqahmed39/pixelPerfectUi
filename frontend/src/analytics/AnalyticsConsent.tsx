import { useEffect, useState } from 'react'
import { analyticsConfigured, getAnalyticsConsent, setAnalyticsConsent } from './googleAnalytics'

export default function AnalyticsConsent() {
  const [consent, setConsent] = useState(getAnalyticsConsent)
  const [mounted, setMounted] = useState(false)

  useEffect(() => setMounted(true), [])

  if (!mounted || !analyticsConfigured || consent) return null

  const choose = (nextConsent: 'granted' | 'denied') => {
    setAnalyticsConsent(nextConsent)
    setConsent(nextConsent)
  }

  return (
    <aside
      aria-label="Analytics preferences"
      style={{
        position: 'fixed', zIndex: 1000, right: '1rem', bottom: '1rem',
        width: 'min(420px, calc(100% - 2rem))', padding: '1rem',
        border: '1px solid rgba(124, 58, 237, .28)', borderRadius: '14px',
        background: '#fff', color: '#172033', boxShadow: '0 18px 55px rgba(15, 23, 42, .2)',
        fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
      }}
    >
      <strong style={{ display: 'block', marginBottom: '.35rem' }}>Help us improve Pixel Perfect UI</strong>
      <p style={{ margin: '0 0 .85rem', color: '#526079', fontSize: '.9rem', lineHeight: 1.5 }}>
        Optional analytics measures anonymous visits and product actions. Advertising storage stays disabled.
      </p>
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '.6rem' }}>
        <button type="button" onClick={() => choose('denied')} style={{ padding: '.55rem .8rem', border: '1px solid #d7deea', borderRadius: '9px', background: '#fff', color: '#344054', cursor: 'pointer' }}>
          Decline
        </button>
        <button type="button" onClick={() => choose('granted')} style={{ padding: '.55rem .8rem', border: 0, borderRadius: '9px', background: '#6d28d9', color: '#fff', cursor: 'pointer', fontWeight: 700 }}>
          Allow analytics
        </button>
      </div>
    </aside>
  )
}
