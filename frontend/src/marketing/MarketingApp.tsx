import { getMarketingPage } from './marketingPages'
import MarketingPage from './MarketingPage'

export default function MarketingApp({ pathname = window.location.pathname }: { pathname?: string }) {
  const page = getMarketingPage(pathname)
  return page ? <MarketingPage page={page} /> : null
}
