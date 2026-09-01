import React from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import AnalyticsConsent from './analytics/AnalyticsConsent.tsx'
import { getAnalyticsConsent, initializeGoogleAnalytics } from './analytics/googleAnalytics.ts'
import ErrorBoundary from './components/ErrorBoundary.tsx'
import { publicMarketingPaths } from './marketing/publicMarketingPaths.ts'

const root = document.getElementById('root')!
if (getAnalyticsConsent() === 'granted') initializeGoogleAnalytics()

const renderPage = (page: React.ReactNode) => {
  const app = (
    <React.StrictMode>
      <ErrorBoundary>
        {page}
        <AnalyticsConsent />
      </ErrorBoundary>
    </React.StrictMode>
  )
  if (root.hasChildNodes()) hydrateRoot(root, app)
  else createRoot(root).render(app)
}

const params = new URLSearchParams(window.location.search)
const pathname = window.location.pathname.replace(/\/+$/, '') || '/'
const isBlog = pathname === '/blog' || pathname.startsWith('/blog/')
const isMarketing = publicMarketingPaths.includes(pathname as (typeof publicMarketingPaths)[number])
const needsApplication = !isBlog && !isMarketing && (pathname !== '/' || Boolean(localStorage.getItem('auth_token')) || params.has('code') || (params.has('email') && params.has('token')))

if (isBlog) {
  import('./blog/BlogApp.tsx').then(({ default: BlogApp }) => {
    renderPage(<BlogApp />)
  })
} else if (isMarketing) {
  import('./marketing/MarketingApp.tsx').then(({ default: MarketingApp }) => renderPage(<MarketingApp />))
} else if (!needsApplication) {
  import('./components/PortfolioLandingPage.tsx').then(({ default: PortfolioLandingPage }) => renderPage(<PortfolioLandingPage />))
} else {
  Promise.all([import('react-router-dom'), import('./App.tsx')]).then(([router, { default: App }]) => {
    root.replaceChildren()
    renderPage(<router.BrowserRouter><App /></router.BrowserRouter>)
  })
}
