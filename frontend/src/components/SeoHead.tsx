import { useEffect } from 'react'
import { useLocation } from 'react-router-dom'
import { privatePageTitle, siteMetadata } from '../seo/siteMetadata'
import { serializeStructuredData } from '../seo/structuredData'

function setMeta(selector: string, attribute: 'name' | 'property', key: string, content: string) {
  let element = document.head.querySelector<HTMLMetaElement>(selector)
  if (!element) {
    element = document.createElement('meta')
    element.setAttribute(attribute, key)
    document.head.appendChild(element)
  }
  element.content = content
}

export default function SeoHead() {
  const { pathname } = useLocation()

  useEffect(() => {
    const isHomepage = pathname === '/'
    document.title = isHomepage ? siteMetadata.title : privatePageTitle
    setMeta('meta[name="robots"]', 'name', 'robots', isHomepage ? 'index,follow,max-image-preview:large' : 'noindex,nofollow')

    const structuredData = document.getElementById('structured-data')
    if (structuredData) structuredData.textContent = isHomepage ? serializeStructuredData() : ''
  }, [pathname])

  return null
}
