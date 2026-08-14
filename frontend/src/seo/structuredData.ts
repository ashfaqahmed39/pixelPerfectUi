import { faqItems } from '../content/portfolioContent'
import { siteMetadata } from './siteMetadata'

export function getStructuredData() {
  const organizationId = `${siteMetadata.url}#organization`
  const websiteId = `${siteMetadata.url}#website`
  const applicationId = `${siteMetadata.url}#application`

  return {
    '@context': 'https://schema.org',
    '@graph': [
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
        url: siteMetadata.url,
        name: siteMetadata.name,
        publisher: { '@id': organizationId },
      },
      {
        '@type': 'SoftwareApplication',
        '@id': applicationId,
        name: siteMetadata.name,
        url: siteMetadata.url,
        description: siteMetadata.description,
        applicationCategory: 'DeveloperApplication',
        operatingSystem: 'Web',
        browserRequirements: 'Requires a modern web browser',
        featureList: [
          'Figma to website visual comparison',
          'Figma to mobile app visual comparison',
          'Uploaded image comparison',
          'Website and mobile app screenshot comparison',
          'Overlay, split, side-by-side, and pixel difference views',
          'Accuracy scores and downloadable reports',
        ],
        publisher: { '@id': organizationId },
      },
      {
        '@type': 'FAQPage',
        '@id': `${siteMetadata.url}#faq`,
        mainEntity: faqItems.map((item) => ({
          '@type': 'Question',
          name: item.question,
          acceptedAnswer: { '@type': 'Answer', text: item.answer },
        })),
      },
    ],
  }
}

export function serializeStructuredData() {
  return JSON.stringify(getStructuredData()).replace(/</g, '\\u003c')
}
