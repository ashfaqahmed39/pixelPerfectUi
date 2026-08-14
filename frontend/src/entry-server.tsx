import React from 'react'
import { renderToString } from 'react-dom/server'
import PortfolioLandingPage from './components/PortfolioLandingPage'
import BlogApp from './blog/BlogApp'
import { blogArticles } from './blog/blogArticles'
import { getBlogMetadata, serializePageStructuredData } from './seo/blogMetadata'
import { serializeStructuredData } from './seo/structuredData'

export function render(pathname = '/') {
  return renderToString(
    <React.StrictMode>
      {pathname === '/' ? <PortfolioLandingPage /> : <BlogApp pathname={pathname} />}
    </React.StrictMode>,
  )
}

export function getPublicRoutes() {
  return ['/blog', ...blogArticles.map((article) => `/blog/${article.slug}`)]
}

export { getBlogMetadata, serializePageStructuredData, serializeStructuredData }
