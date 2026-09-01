import { readFile, readdir } from 'node:fs/promises'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const html = await readFile(resolve(root, 'dist/index.html'), 'utf8')
const robots = await readFile(resolve(root, 'dist/robots.txt'), 'utf8')
const sitemap = await readFile(resolve(root, 'dist/sitemap.xml'), 'utf8')
const failures = []

const expect = (condition, message) => { if (!condition) failures.push(message) }
expect(html.includes('<title>Pixel Perfect UI | Figma &amp; Image Comparison for Web and Apps</title>'), 'SEO title is missing')
expect(html.includes('name="description"'), 'Meta description is missing')
expect(/<link rel="canonical" href="https:\/\/pixelperfectui\.io\/"\s*\/>/.test(html), 'Canonical URL is missing or incorrect')
expect(html.includes('https://pixelperfectui.io/og/pixel-perfect-ui-comparison.svg'), 'Absolute social image is missing')
expect(html.includes('Match Every UI'), 'Homepage was not prerendered')
expect((html.match(/<h1\b/g) || []).length === 1, 'Homepage must contain exactly one H1')
expect(html.includes('Figma') && html.includes('Mobile App') && html.includes('Website'), 'Supported comparison workflows are missing')
expect(html.includes('Figma Upload') && html.includes('Website Upload') && html.includes('Mobile Upload'), 'Upload-to-upload workflows are missing')
expect(!html.includes('__STRUCTURED_DATA__'), 'Structured data placeholder was not replaced')
expect(html.includes('"@type":"FAQPage"') && html.includes('"@type":"SoftwareApplication"'), 'Required JSON-LD types are missing')
expect(!/Company A|Trusted by 2,400|Jamie Owusu|Alex Chen/.test(html), 'Unverified social proof remains')
expect(html.includes('Tested across projects for') && html.includes('Vivasoft logo') && html.includes('Xsolla logo') && html.includes('80 Level logo') && html.includes('Last Man Stands logo'), 'Tested project logo strip is missing')
expect(html.includes('mailto:support.pixelperfectui@gmail.com?subject=Pixel%20Perfect%20UI%20Support'), 'Support email link is missing')
expect(!html.includes('aria-label="Figma to Website"'), 'Decorative capability flow uses a prohibited ARIA label')
expect(html.includes('last-man-stands.webp'), 'Optimized LMS logo is missing')
expect(html.includes('last-man-stands@2x.webp 2x'), 'LMS logo is missing its high-density responsive source')
expect(!html.includes('fonts.googleapis.com'), 'Homepage still has a render-blocking Google Fonts request')
expect(html.includes('href="/blog"'), 'Homepage blog navigation link is missing')
expect(html.includes('src="/assets/demo/pixel-perfect-ui-product-demo.mp4"'), 'Product demo video URL is missing')
expect(html.includes('poster="/assets/demo/pixel-perfect-ui-product-demo-thumbnail.webp"'), 'Product demo thumbnail URL is missing')
expect(html.includes('preload="metadata"') && html.includes('playsinline=""'), 'Product demo video is not configured for efficient mobile playback')
expect(!/<video[^>]+autoplay/i.test(html), 'Product demo video must not autoplay')
expect(html.includes('href="#product-demo"'), 'Watch Demo does not link to the product video')

const assetNames = await readdir(resolve(root, 'dist/assets'))
const entryScriptMatch = html.match(/<script type="module" crossorigin src="\/assets\/([^"]+\.js)"><\/script>/)
expect(Boolean(entryScriptMatch), 'Homepage entry script is missing')
if (entryScriptMatch) {
  const entryScript = await readFile(resolve(root, 'dist/assets', entryScriptMatch[1]))
  expect(entryScript.byteLength < 230_000, `Homepage JavaScript is too large: ${entryScript.byteLength} bytes`)
  expect(assetNames.includes(`${entryScriptMatch[1]}.map`), 'Homepage JavaScript source map is missing')
}

const inlineCssMatch = html.match(/<style data-critical="portfolio">([\s\S]*?)<\/style>/)
expect(Boolean(inlineCssMatch), 'Homepage critical stylesheet is not inlined')
expect(!/<link rel="stylesheet"[^>]+index-[^>]+\.css/.test(html), 'Homepage still has a render-blocking stylesheet request')
if (inlineCssMatch) {
  expect(Buffer.byteLength(inlineCssMatch[1]) < 60_000, 'Inlined homepage CSS is too large')
  expect(!inlineCssMatch[1].includes('.blog-shell'), 'Blog CSS leaked into homepage critical CSS')
}
expect(robots.includes('Sitemap: https://pixelperfectui.io/sitemap.xml'), 'robots.txt sitemap is incorrect')

const blogSlugs = [
  'pixel-perfect-ui-testing-guide',
  'ui-testing-vs-visual-testing-vs-visual-regression',
  'web-ui-testing-checklist',
  'mobile-app-ui-testing-guide',
  'visual-qa-workflow-figma-to-production',
  'visual-qa-for-product-managers',
  'qa-testing-reports-accuracy-heatmaps-defects',
  'vivasoft-visual-testing-workflow',
  'website-revamp-visual-qa-xsolla-80-level',
  'mobile-app-visual-qa-last-man-stands',
]
const blogRoutes = ['/blog', ...blogSlugs.map((slug) => `/blog/${slug}`)]
const marketingRoutes = [
  '/figma-to-website-comparison',
  '/figma-to-mobile-app-comparison',
  '/pixel-perfect-ui-testing',
  '/visual-regression-testing',
  '/website-screenshot-comparison',
  '/ui-testing-tool',
  '/use-cases',
]
const publicRoutes = [...marketingRoutes, ...blogRoutes]
const titles = new Set()
const descriptions = new Set()

for (const route of publicRoutes) {
  const routeHtml = await readFile(resolve(root, 'dist', route.slice(1), 'index.html'), 'utf8')
  const canonical = `https://pixelperfectui.io${route}`
  const title = routeHtml.match(/<title>(.*?)<\/title>/)?.[1]
  const description = routeHtml.match(/<meta name="description" content="([^"]+)"/i)?.[1]
  expect(routeHtml.includes(`<link rel="canonical" href="${canonical}" />`), `${route} canonical is missing or incorrect`)
  expect(routeHtml.includes('content="index,follow,max-image-preview:large"'), `${route} is not indexable`)
  expect((routeHtml.match(/<h1\b/g) || []).length === 1, `${route} must contain exactly one H1`)
  expect(Boolean(title) && !titles.has(title), `${route} title is missing or duplicated`)
  expect(Boolean(description) && !descriptions.has(description), `${route} description is missing or duplicated`)
  if (title) titles.add(title)
  if (description) descriptions.add(description)
  expect(!routeHtml.includes('__STRUCTURED_DATA__'), `${route} structured data placeholder remains`)
  if (route.startsWith('/blog')) {
    expect(/<link rel="stylesheet" crossorigin href="\/assets\/BlogLayout-[^"]+\.css">/.test(routeHtml), `${route} blog stylesheet is missing`)
  } else {
    expect(/<link rel="stylesheet" crossorigin href="\/assets\/MarketingApp-[^"]+\.css">/.test(routeHtml), `${route} marketing stylesheet is missing`)
    expect(routeHtml.includes('"@type":"WebPage"') && routeHtml.includes('"@type":"FAQPage"'), `${route} marketing schema is incomplete`)
    expect(routeHtml.includes('Start a comparison'), `${route} conversion action is missing`)
  }
  expect(sitemap.includes(`<loc>${canonical}</loc>`), `${route} is missing from sitemap`)
  if (route.startsWith('/blog/')) {
    expect(routeHtml.includes('"@type":"BlogPosting"'), `${route} BlogPosting schema is missing`)
    expect(routeHtml.includes('"@type":"BreadcrumbList"'), `${route} breadcrumb schema is missing`)
    expect(routeHtml.includes('<article class="blog-article">'), `${route} article content was not prerendered`)
  }
  if (routeHtml.includes('Illustrative example')) {
    expect(routeHtml.includes('they are not measured client results'), `${route} illustrative metrics lack disclosure`)
  }
}

expect(sitemap.includes('<loc>https://pixelperfectui.io/</loc>'), 'Homepage is missing from sitemap')
expect((sitemap.match(/<loc>/g) || []).length === publicRoutes.length + 1, `Sitemap must contain exactly ${publicRoutes.length + 1} public URLs`)
expect(!/\/compare<|\/admin<|\/login</.test(sitemap), 'Private route appears in sitemap')

if (failures.length) throw new Error(`SEO checks failed:\n- ${failures.join('\n- ')}`)
console.log(`SEO checks passed for the homepage and ${publicRoutes.length} public routes`)
