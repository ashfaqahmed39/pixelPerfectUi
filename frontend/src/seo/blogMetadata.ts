import { blogArticles, getArticleWordCount, getBlogArticle, getReadingMinutes } from '../blog/blogArticles'
import { siteMetadata } from './siteMetadata'

export interface PublicPageMetadata {
  title: string
  description: string
  canonical: string
  type: 'website' | 'article'
  robots: string
  kind: 'blog' | 'marketing'
  modifiedAt: string
  publishedAt?: string
  structuredData: object
}

const organizationId = `${siteMetadata.url}#organization`
const websiteId = `${siteMetadata.url}#website`

const baseGraph = [
  {
    '@type': 'Organization',
    '@id': organizationId,
    name: siteMetadata.name,
    url: siteMetadata.url,
    logo: `${siteMetadata.url}assets/branding/pixelperfect-logo.png`,
  },
  {
    '@type': 'WebSite',
    '@id': websiteId,
    name: siteMetadata.name,
    url: siteMetadata.url,
    publisher: { '@id': organizationId },
  },
]

export function getBlogMetadata(pathname: string): PublicPageMetadata | undefined {
  const normalizedPath = pathname.replace(/\/+$/, '') || '/'
  if (normalizedPath === '/blog') {
    const canonical = `${siteMetadata.url}blog`
    return {
      title: `Visual QA & UI Testing Blog | ${siteMetadata.name}`,
      description: 'Practical guides for pixel perfect UI testing, web and mobile visual QA, regression testing, product reviews, and actionable QA reports.',
      canonical,
      type: 'website',
      kind: 'blog',
      modifiedAt: blogArticles.reduce((latest, article) => article.modifiedAt > latest ? article.modifiedAt : latest, '1970-01-01'),
      robots: 'index,follow,max-image-preview:large',
      structuredData: {
        '@context': 'https://schema.org',
        '@graph': [
          ...baseGraph,
          {
            '@type': 'Blog',
            '@id': `${canonical}#blog`,
            name: 'Pixel Perfect UI Visual QA Journal',
            url: canonical,
            description: 'Practical visual QA and UI testing guidance for product teams.',
            publisher: { '@id': organizationId },
            blogPost: blogArticles.map((article) => ({ '@id': `${siteMetadata.url}blog/${article.slug}#article` })),
          },
        ],
      },
    }
  }

  const match = normalizedPath.match(/^\/blog\/([^/]+)$/)
  const article = match ? getBlogArticle(decodeURIComponent(match[1])) : undefined
  if (!article) return undefined

  const canonical = `${siteMetadata.url}blog/${article.slug}`
  return {
    title: `${article.title} | ${siteMetadata.name}`,
    description: article.description,
    canonical,
    type: 'article',
    kind: 'blog',
    modifiedAt: article.modifiedAt,
    publishedAt: article.publishedAt,
    robots: 'index,follow,max-image-preview:large',
    structuredData: {
      '@context': 'https://schema.org',
      '@graph': [
        ...baseGraph,
        {
          '@type': 'BlogPosting',
          '@id': `${canonical}#article`,
          headline: article.title,
          description: article.description,
          url: canonical,
          mainEntityOfPage: canonical,
          datePublished: article.publishedAt,
          dateModified: article.modifiedAt,
          image: siteMetadata.image,
          wordCount: getArticleWordCount(article),
          timeRequired: `PT${getReadingMinutes(article)}M`,
          keywords: article.keywords.join(', '),
          author: { '@id': organizationId },
          publisher: { '@id': organizationId },
          isPartOf: { '@id': `${siteMetadata.url}blog#blog` },
        },
        {
          '@type': 'BreadcrumbList',
          '@id': `${canonical}#breadcrumb`,
          itemListElement: [
            { '@type': 'ListItem', position: 1, name: 'Home', item: siteMetadata.url },
            { '@type': 'ListItem', position: 2, name: 'Blog', item: `${siteMetadata.url}blog` },
            { '@type': 'ListItem', position: 3, name: article.title, item: canonical },
          ],
        },
      ],
    },
  }
}

export function serializePageStructuredData(data: object) {
  return JSON.stringify(data).replace(/</g, '\\u003c')
}
