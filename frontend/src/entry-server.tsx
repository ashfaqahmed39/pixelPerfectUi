import React from 'react'
import { renderToString } from 'react-dom/server'
import PortfolioLandingPage from './components/PortfolioLandingPage'
import BlogApp from './blog/BlogApp'
import { blogArticles } from './blog/blogArticles'
import MarketingApp from './marketing/MarketingApp'
import { publicMarketingPaths } from './marketing/publicMarketingPaths'
import { serializePageStructuredData } from './seo/blogMetadata'
import { getPublicMetadata } from './seo/publicMetadata'
import { serializeStructuredData } from './seo/structuredData'

export function render(pathname = '/') {
  const page = pathname === '/'
    ? <PortfolioLandingPage />
    : pathname === '/blog' || pathname.startsWith('/blog/')
      ? <BlogApp pathname={pathname} />
      : <MarketingApp pathname={pathname} />
  return renderToString(
    <React.StrictMode>
      {page}
    </React.StrictMode>,
  )
}

export function getPublicRoutes() {
  return [...publicMarketingPaths, '/blog', ...blogArticles.map((article) => `/blog/${article.slug}`)]
}

export { getPublicMetadata, serializePageStructuredData, serializeStructuredData }
