import React from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import ErrorBoundary from './components/ErrorBoundary.tsx'
import PortfolioLandingPage from './components/PortfolioLandingPage.tsx'

const root = document.getElementById('root')!
const landingPage = (
  <React.StrictMode>
    <ErrorBoundary>
      <PortfolioLandingPage />
    </ErrorBoundary>
  </React.StrictMode>
)

const params = new URLSearchParams(window.location.search)
const isBlog = window.location.pathname === '/blog' || window.location.pathname.startsWith('/blog/')
const needsApplication = !isBlog && (window.location.pathname !== '/' || Boolean(localStorage.getItem('auth_token')) || params.has('code') || (params.has('email') && params.has('token')))

if (isBlog) {
  import('./blog/BlogApp.tsx').then(({ default: BlogApp }) => {
    const blog = <React.StrictMode><ErrorBoundary><BlogApp /></ErrorBoundary></React.StrictMode>
    if (root.hasChildNodes()) hydrateRoot(root, blog)
    else createRoot(root).render(blog)
  })
} else if (!needsApplication) {
  if (root.hasChildNodes()) hydrateRoot(root, landingPage)
  else createRoot(root).render(landingPage)
} else {
  Promise.all([import('react-router-dom'), import('./App.tsx')]).then(([router, { default: App }]) => {
    root.replaceChildren()
    createRoot(root).render(
      <React.StrictMode>
        <ErrorBoundary>
          <router.BrowserRouter><App /></router.BrowserRouter>
        </ErrorBoundary>
      </React.StrictMode>,
    )
  })
}
