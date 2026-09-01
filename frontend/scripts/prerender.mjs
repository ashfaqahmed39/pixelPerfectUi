import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const templatePath = resolve(root, 'dist/index.html')
const serverEntryPath = resolve(root, 'dist-server/entry-server.js')
const { getPublicMetadata, getPublicRoutes, render, serializePageStructuredData, serializeStructuredData } = await import(serverEntryPath)
const template = await readFile(templatePath, 'utf8')
const manifest = JSON.parse(await readFile(resolve(root, 'dist/.vite/manifest.json'), 'utf8'))

function findManifestKey(source, name) {
  return Object.entries(manifest).find(([, entry]) => entry.src === source || entry.name === name)?.[0]
}

function collectStylesheets(key, visited = new Set()) {
  if (!key || visited.has(key)) return []
  visited.add(key)
  const entry = manifest[key]
  if (!entry) return []
  return [...(entry.css || []), ...(entry.imports || []).flatMap((importedKey) => collectStylesheets(importedKey, visited))]
}

const homepageStylesheets = collectStylesheets(findManifestKey('src/components/PortfolioLandingPage.tsx', 'PortfolioLandingPage'))
const blogStylesheets = collectStylesheets(findManifestKey('src/blog/BlogApp.tsx', 'BlogApp'))
const marketingStylesheets = collectStylesheets(findManifestKey('src/marketing/MarketingApp.tsx', 'MarketingApp'))
if (!homepageStylesheets.length) throw new Error('Homepage stylesheet was not emitted by the client build')
if (!blogStylesheets.length) throw new Error('Blog stylesheet was not emitted by the client build')
if (!marketingStylesheets.length) throw new Error('Marketing stylesheet was not emitted by the client build')

const homepageCss = (await Promise.all(homepageStylesheets.map((asset) => readFile(resolve(root, 'dist', asset), 'utf8')))).join('\n')
const homepageHtml = render('/')
if (!homepageHtml.includes('Match Every UI')) throw new Error('Homepage prerender did not produce the expected content')

const homepageOutput = template
  .replace('<div id="root"></div>', `<div id="root">${homepageHtml}</div>`)
  .replace('__STRUCTURED_DATA__', serializeStructuredData())
  .replace('</head>', `    <style data-critical="portfolio">${homepageCss}</style>\n  </head>`)
await writeFile(templatePath, homepageOutput)

function escapeAttribute(value) {
  return value.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

function setMeta(html, metadata) {
  const escapedTitle = escapeAttribute(metadata.title)
  const escapedDescription = escapeAttribute(metadata.description)
  const escapedCanonical = escapeAttribute(metadata.canonical)
  const pageHtml = html
    .replace(/<title>.*?<\/title>/, `<title>${escapedTitle}</title>`)
    .replace(/<meta name="description" content="[^"]*"\s*\/>/, `<meta name="description" content="${escapedDescription}" />`)
    .replace(/<meta name="robots" content="[^"]*"\s*\/>/, `<meta name="robots" content="${metadata.robots}" />`)
    .replace(/<link rel="canonical" href="[^"]*"\s*\/>/, `<link rel="canonical" href="${escapedCanonical}" />`)
    .replace(/<meta property="og:type" content="[^"]*"\s*\/>/, `<meta property="og:type" content="${metadata.type}" />`)
    .replace(/<meta property="og:title" content="[^"]*"\s*\/>/, `<meta property="og:title" content="${escapedTitle}" />`)
    .replace(/<meta property="og:description" content="[^"]*"\s*\/>/, `<meta property="og:description" content="${escapedDescription}" />`)
    .replace(/<meta property="og:url" content="[^"]*"\s*\/>/, `<meta property="og:url" content="${escapedCanonical}" />`)
    .replace(/<meta name="twitter:title" content="[^"]*"\s*\/>/, `<meta name="twitter:title" content="${escapedTitle}" />`)
    .replace(/<meta name="twitter:description" content="[^"]*"\s*\/>/, `<meta name="twitter:description" content="${escapedDescription}" />`)
  if (metadata.type !== 'article') return pageHtml
  return pageHtml.replace('</head>', `    <meta property="article:published_time" content="${metadata.publishedAt}" />\n    <meta property="article:modified_time" content="${metadata.modifiedAt}" />\n  </head>`)
}

for (const route of getPublicRoutes()) {
  const metadata = getPublicMetadata(route)
  if (!metadata) throw new Error(`Missing metadata for ${route}`)
  const appHtml = render(route)
  if (!appHtml.includes('<h1')) throw new Error(`Public route ${route} did not render an H1`)
  const stylesheets = metadata.kind === 'blog' ? blogStylesheets : marketingStylesheets
  const stylesheetLinks = stylesheets.map((asset) => `    <link rel="stylesheet" crossorigin href="/${asset}">`).join('\n')
  const output = setMeta(template, metadata)
    .replace('</head>', `${stylesheetLinks}\n  </head>`)
    .replace('<div id="root"></div>', `<div id="root">${appHtml}</div>`)
    .replace('__STRUCTURED_DATA__', serializePageStructuredData(metadata.structuredData))
  const outputDirectory = resolve(root, 'dist', route.slice(1))
  await mkdir(outputDirectory, { recursive: true })
  await writeFile(resolve(outputDirectory, 'index.html'), output)
}

const sitemapUrls = [
  { location: 'https://pixelperfectui.io/', modified: '2026-08-26' },
  ...getPublicRoutes().map((route) => ({ location: `https://pixelperfectui.io${route}`, modified: getPublicMetadata(route).modifiedAt })),
]
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${sitemapUrls.map(({ location, modified }) => `  <url>\n    <loc>${location}</loc>\n    <lastmod>${modified}</lastmod>\n  </url>`).join('\n')}
</urlset>
`
await writeFile(resolve(root, 'dist/sitemap.xml'), sitemap)
