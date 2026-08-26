# Pixel Perfect UI SEO Operations

This runbook covers the free account-side work required after deploying the repository SEO implementation.

## 1. Configure GA4

1. Open [Google Analytics](https://analytics.google.com/) with the company Google account.
2. Create a GA4 property for `Pixel Perfect UI` and a web stream for `https://pixelperfectui.io`.
3. Copy the measurement ID in the form `G-ABC123DE45`.
4. Set `VITE_GA_MEASUREMENT_ID` in the production build environment.
5. Rebuild the frontend image because Vite embeds public environment values at build time.
6. Accept analytics in the site banner and use GA4 DebugView or the browser network panel to confirm the `page_view` request.

The site records `login`, `sign_up`, `comparison_start`, `comparison_complete`, and `cta_click`. Events contain workflow categories only; do not add email addresses, target URLs, Figma tokens, job IDs, or other sensitive values.

## 2. Configure Google Search Console

1. Open [Google Search Console](https://search.google.com/search-console/).
2. Add a Domain property for `pixelperfectui.io`.
3. Add the provided TXT verification record to the domain DNS zone.
4. After verification, submit `https://pixelperfectui.io/sitemap.xml`.
5. Inspect the homepage, each commercial landing page, `/blog`, and one article.
6. Request indexing only after the deployed URL returns HTTP 200, the intended canonical, and complete prerendered content.

Use the Domain property rather than an URL-prefix property so HTTPS and hostname variants remain visible together.

## 3. Configure Bing Webmaster Tools

1. Open [Bing Webmaster Tools](https://www.bing.com/webmasters/).
2. Import the verified Search Console property.
3. Submit the same sitemap and inspect the public landing pages.

## 4. Deployment Checks

Run before deployment:

```bash
cd frontend
npm run verify
npm run lint
```

Run against production after deployment:

```bash
curl -sS -A "Mozilla/5.0 SEO Check" -o /dev/null -w '%{http_code}\n' https://pixelperfectui.io/not-a-real-page
curl -sS -A "Mozilla/5.0 SEO Check" -D - -o /dev/null https://pixelperfectui.io/compare
curl -sS -A "Googlebot" https://pixelperfectui.io/figma-to-website-comparison
```

Expected results:

- Unknown pages return `404`.
- Private application pages include `X-Robots-Tag: noindex, nofollow`.
- Public pages return one H1, unique metadata, canonical URL, visible content, and JSON-LD without JavaScript execution.
- Public trailing-slash variants redirect to the canonical no-slash URL.

Also validate representative pages with PageSpeed Insights, Google Rich Results Test, Schema.org Validator, and Search Console URL Inspection.

## 5. Weekly Zero-Cost SEO Routine

1. Review Search Console queries, pages, countries, indexing, and Core Web Vitals.
2. Improve pages ranking from positions 6-20 before adding similar pages.
3. Rewrite titles or descriptions when impressions are growing but click-through rate is weak.
4. Add internal links only where they help someone continue the same task.
5. Expand articles with real product screenshots, tested workflows, citations, or approved case evidence.
6. Request relevant links from actual clients and partners and submit only to legitimate free product directories.
7. Avoid paid links, mass guest posts, fake reviews, fabricated metrics, doorway pages, and keyword stuffing.

Track top-five progress for narrow terms first: `pixel perfect testing tool`, `pixel perfect UI testing`, `compare Figma design with website`, `Figma to website comparison tool`, and `website screenshot comparison tool`. Treat `UI testing tools`, `visual testing tools`, and `visual regression testing tools` as longer-term competitive targets.
