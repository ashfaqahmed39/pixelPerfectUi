import { getMarketingPage } from '../marketing/marketingPages'
import { siteMetadata } from './siteMetadata'
import type { PublicPageMetadata } from './blogMetadata'

const organizationId = `${siteMetadata.url}#organization`
const applicationId = `${siteMetadata.url}#application`

export function getMarketingMetadata(pathname: string): PublicPageMetadata | undefined {
  const page = getMarketingPage(pathname)
  if (!page) return undefined

  const canonical = `${siteMetadata.url}${page.path.slice(1)}`
  return {
    title: page.title,
    description: page.description,
    canonical,
    type: 'website',
    kind: 'marketing',
    modifiedAt: page.modifiedAt,
    robots: 'index,follow,max-image-preview:large',
    structuredData: {
      '@context': 'https://schema.org',
      '@graph': [
        {
          '@type': 'WebPage',
          '@id': `${canonical}#webpage`,
          name: page.title,
          description: page.description,
          url: canonical,
          dateModified: page.modifiedAt,
          about: { '@id': applicationId },
          publisher: { '@id': organizationId },
        },
        {
          '@type': 'BreadcrumbList',
          '@id': `${canonical}#breadcrumb`,
          itemListElement: [
            { '@type': 'ListItem', position: 1, name: 'Home', item: siteMetadata.url },
            { '@type': 'ListItem', position: 2, name: page.eyebrow, item: canonical },
          ],
        },
        {
          '@type': 'FAQPage',
          '@id': `${canonical}#faq`,
          mainEntity: page.faqs.map((faq) => ({
            '@type': 'Question',
            name: faq.question,
            acceptedAnswer: { '@type': 'Answer', text: faq.answer },
          })),
        },
        {
          '@type': 'SoftwareApplication',
          '@id': applicationId,
          name: siteMetadata.name,
          url: siteMetadata.url,
          description: siteMetadata.description,
          applicationCategory: 'DeveloperApplication',
          operatingSystem: 'Web',
          publisher: { '@id': organizationId },
        },
        {
          '@type': 'Organization',
          '@id': organizationId,
          name: siteMetadata.name,
          url: siteMetadata.url,
          logo: `${siteMetadata.url}assets/branding/pixelperfect-logo.png`,
        },
      ],
    },
  }
}
