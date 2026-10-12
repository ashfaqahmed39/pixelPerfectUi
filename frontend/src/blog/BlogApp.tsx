import { getBlogArticle } from './blogArticles'
import BlogArticlePage from './BlogArticlePage'
import BlogIndexPage from './BlogIndexPage'
import BlogNotFoundPage from './BlogNotFoundPage'

export default function BlogApp({ pathname = window.location.pathname }: { pathname?: string }) {
  const normalizedPath = pathname.replace(/\/+$/, '') || '/'
  if (normalizedPath === '/blog') return <BlogIndexPage />
  const match = normalizedPath.match(/^\/blog\/([^/]+)$/)
  const article = match ? getBlogArticle(decodeURIComponent(match[1])) : undefined
  return article ? <BlogArticlePage article={article} /> : <BlogNotFoundPage />
}
