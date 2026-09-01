import { getArticleProductPath, getBlogPath, getReadingMinutes, getRelatedArticles } from './blogArticles'
import type { BlogArticle } from './blogTypes'
import BlogLayout from './BlogLayout'

export default function BlogArticlePage({ article }: { article: BlogArticle }) {
  const relatedArticles = getRelatedArticles(article)
  return (
    <BlogLayout>
      <main>
        <article className="blog-article">
          <header className="blog-article-header blog-container">
            <nav className="blog-breadcrumbs" aria-label="Breadcrumb">
              <a href="/">Home</a><span>/</span><a href="/blog">Blog</a><span>/</span><span aria-current="page">{article.category}</span>
            </nav>
            <div className="blog-article-category">{article.category}</div>
            <h1>{article.title}</h1>
            <p className="blog-article-summary">{article.summary}</p>
            <div className="blog-article-byline">
              <span>Pixel Perfect UI Editorial</span>
              <span>Published <time dateTime={article.publishedAt}>{article.publishedAt}</time></span>
              <span>Updated <time dateTime={article.modifiedAt}>{article.modifiedAt}</time></span>
              <span>{getReadingMinutes(article)} min read</span>
            </div>
          </header>

          <div className="blog-container blog-article-layout">
            <aside className="blog-toc">
              <span>In this article</span>
              <nav aria-label="Table of contents">
                {article.sections.map((section) => <a key={section.id} href={`#${section.id}`}>{section.title}</a>)}
              </nav>
            </aside>
            <div className="blog-prose">
              <p className="blog-lead">{article.description}</p>
              {article.sections.map((section) => (
                <section key={section.id} id={section.id}>
                  <h2>{section.title}</h2>
                  {section.paragraphs?.map((paragraph) => <p key={paragraph}>{paragraph}</p>)}
                  {section.bullets && <ul>{section.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}</ul>}
                  {section.callout && (
                    <aside className={`blog-callout ${section.callout.illustrative ? 'is-illustrative' : ''}`}>
                      <strong>{section.callout.title}</strong>
                      <p>{section.callout.text}</p>
                    </aside>
                  )}
                </section>
              ))}
              <section id="next-step" className="blog-inline-cta">
                <span className="blog-kicker">Put the workflow into practice</span>
                <h2>See visual differences instead of describing them.</h2>
                <p>Compare Figma or image references with websites and mobile apps using visual evidence your whole team can review.</p>
                <a href={getArticleProductPath(article)} className="blog-button">Explore the related workflow</a>
              </section>
            </div>
          </div>
        </article>

        <section className="blog-container blog-related" aria-labelledby="related-title">
          <span className="blog-kicker">Continue reading</span>
          <h2 id="related-title">Related visual QA guides</h2>
          <div className="blog-related-grid">
            {relatedArticles.map((related) => (
              <article key={related.slug}>
                <span>{related.category}</span>
                <h3><a href={getBlogPath(related)}>{related.title}</a></h3>
                <p>{related.summary}</p>
              </article>
            ))}
          </div>
        </section>
      </main>
    </BlogLayout>
  )
}
