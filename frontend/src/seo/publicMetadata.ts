import { getBlogMetadata } from './blogMetadata'
import { getMarketingMetadata } from './marketingMetadata'

export function getPublicMetadata(pathname: string) {
  return getBlogMetadata(pathname) || getMarketingMetadata(pathname)
}
