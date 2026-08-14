import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { resolve } from 'node:path'

const root = resolve(import.meta.dirname, '..')
const templatePath = resolve(root, 'dist/index.html')
const serverEntryPath = resolve(root, 'dist-server/entry-server.js')
const { getBlogMetadata, getPublicRoutes, render, serializePageStructuredData, serializeStructuredData } = await import(serverEntryPath)
const template = await readFile(templatePath, 'utf8')
const manifest = JSON.parse(await readFile(resolve(root, 'dist/.vite/manifest.json'), 'utf8'))
const blogStylesheet = manifest['src/blog/BlogApp.tsx']?.css?.[0]
if (!blogStylesheet) throw new Error('Blog stylesheet was not emitted by the client build')

const stylesheetMatch = template.match(/<link rel="stylesheet" crossorigin href="\/assets\/([^"]+\.css)">/)
if (!stylesheetMatch) throw new Error('Public stylesheet was not emitted by the client build')

const stylesheet = await readFile(resolve(root, 'dist/assets', stylesheetMatch[1]), 'utf8')
const homepageHtml = render('/')
if (!homepageHtml.includes('Match Every UI')) throw new Error('Homepage prerender did not produce the expected content')

const homepageOutput = template
  .replace('<div id="root"></div>', `<div id="root">${homepageHtml}</div>`)
  .replace('__STRUCTURED_DATA__', serializeStructuredData())
  .replace(stylesheetMatch[0], `<style data-critical="portfolio">${stylesheet}</style>`)
await writeFile(templatePath, homepageOutput)

function escapeAttribute(value) {
  return value.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}

function setMeta(html, metadata) {
  const escapedTitle = escapeAttribute(metadata.title)
  const escapedDescription = escapeAttribute(metadata.description)
  const escapedCanonical = escapeAttribute(metadata.canonical)
  return html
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
}

for (const route of getPublicRoutes()) {
  const metadata = getBlogMetadata(route)
  if (!metadata) throw new Error(`Missing metadata for ${route}`)
  const appHtml = render(route)
  if (!appHtml.includes('<h1')) throw new Error(`Public route ${route} did not render an H1`)
  const output = setMeta(template, metadata)
    .replace('</head>', `    <link rel="stylesheet" crossorigin href="/${blogStylesheet}">\n  </head>`)
    .replace('<div id="root"></div>', `<div id="root">${appHtml}</div>`)
    .replace('__STRUCTURED_DATA__', serializePageStructuredData(metadata.structuredData))
  const outputDirectory = resolve(root, 'dist', route.slice(1))
  await mkdir(outputDirectory, { recursive: true })
  await writeFile(resolve(outputDirectory, 'index.html'), output)
}

const sitemapUrls = [
  { location: 'https://pixelperfectui.io/', modified: '2026-08-13' },
  ...getPublicRoutes().map((route) => ({ location: `https://pixelperfectui.io${route}`, modified: '2026-08-13' })),
]
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
${sitemapUrls.map(({ location, modified }) => `  <url>\n    <loc>${location}</loc>\n    <lastmod>${modified}</lastmod>\n  </url>`).join('\n')}
</urlset>
`
await writeFile(resolve(root, 'dist/sitemap.xml'), sitemap)
