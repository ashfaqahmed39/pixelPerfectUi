import { trackCtaClick } from '../analytics/googleAnalytics'
import BlogLayout from '../blog/BlogLayout'
import type { MarketingPageContent } from './marketingPages'
import { getMarketingPage } from './marketingPages'
import './marketing.css'

export default function MarketingPage({ page }: { page: MarketingPageContent }) {
  const relatedPages = page.relatedPaths.flatMap((path) => {
    const related = getMarketingPage(path)
    return related ? [related] : []
  })

  return (
    <BlogLayout activePage="marketing">
      <main className="marketing-page">
        <section className="marketing-hero">
          <div className="blog-container marketing-hero-grid">
            <div>
              <span className="blog-eyebrow">{page.eyebrow}</span>
              <h1>{page.heading}</h1>
              <p>{page.lead}</p>
              <div className="marketing-actions">
                <a href="/compare" className="blog-button" onClick={() => trackCtaClick(page.path, '/compare')}>Start a comparison</a>
                <a href="#workflow" className="marketing-secondary">See the workflow</a>
              </div>
            </div>
            <div className="marketing-evidence" aria-label="Supported comparison evidence">
              <img src="/assets/demo/pixel-perfect-ui-product-demo-thumbnail.webp" alt="Pixel Perfect UI visual comparison report showing design and implementation evidence" width="1280" height="720" />
              <div className="marketing-benefits">
                {page.benefits.map((benefit) => <span key={benefit}>{benefit}</span>)}
              </div>
            </div>
          </div>
        </section>

        <section id="workflow" className="blog-container marketing-sections" aria-label={`${page.eyebrow} workflow`}>
          {page.sections.map((section, index) => (
            <article key={section.title}>
              <span>{String(index + 1).padStart(2, '0')}</span>
              <div>
                <h2>{section.title}</h2>
                {section.paragraphs?.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
                {section.bullets && <ul>{section.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}</ul>}
              </div>
            </article>
          ))}
        </section>

        <section className="marketing-audiences">
          <div className="blog-container">
            <span className="blog-kicker">Built for product delivery</span>
            <h2>Useful evidence for every reviewer</h2>
            <div className="marketing-audience-grid">
              {page.audiences.map((audience) => <article key={audience.name}><h3>{audience.name}</h3><p>{audience.outcome}</p></article>)}
            </div>
          </div>
        </section>

        <section className="blog-container marketing-faq" aria-labelledby="marketing-faq-title">
          <span className="blog-kicker">Questions and answers</span>
          <h2 id="marketing-faq-title">What teams ask before comparing</h2>
          {page.faqs.map((faq) => <details key={faq.question}><summary>{faq.question}</summary><p>{faq.answer}</p></details>)}
        </section>

        <section className="blog-container marketing-related" aria-labelledby="marketing-related-title">
          <span className="blog-kicker">Continue exploring</span>
          <h2 id="marketing-related-title">Related visual QA workflows</h2>
          <div>
            {relatedPages.map((related) => <a key={related.path} href={related.path}><strong>{related.eyebrow}</strong><span>{related.description}</span></a>)}
          </div>
        </section>

        <section className="blog-container blog-cta">
          <span className="blog-kicker">Move from opinion to evidence</span>
          <h2>Compare the interface you built with the reference you approved.</h2>
          <p>Configure the source, capture, viewport, and comparison views in one visual QA workflow.</p>
          <a href="/compare" className="blog-button" onClick={() => trackCtaClick(`${page.path}:footer`, '/compare')}>Try Pixel Perfect UI</a>
        </section>
      </main>
    </BlogLayout>
  )
}
