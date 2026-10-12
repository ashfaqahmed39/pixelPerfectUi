import { blogArticles, getBlogPath, getReadingMinutes } from './blogArticles'
import BlogLayout from './BlogLayout'

const featuredArticle = blogArticles.find((article) => article.featured) ?? blogArticles[0]
const categories = [...new Set(blogArticles.map((article) => article.category))]

function ArticleCard({ article }: { article: (typeof blogArticles)[number] }) {
  return (
    <article className="blog-card">
      <div className="blog-card-meta">
        <span>{article.category}</span>
        <span>{getReadingMinutes(article)} min read</span>
      </div>
      <h2><a href={getBlogPath(article)}>{article.title}</a></h2>
      <p>{article.summary}</p>
      <a href={getBlogPath(article)} className="blog-read-link" aria-label={`Read ${article.title}`}>
        Read article <span aria-hidden="true">→</span>
      </a>
    </article>
  )
}

export default function BlogIndexPage() {
  return (
    <BlogLayout>
      <main>
        <section className="blog-hero">
          <div className="blog-container">
            <span className="blog-eyebrow">Visual QA Journal</span>
            <h1>Sharper interfaces start with clearer quality signals.</h1>
            <p>Practical field notes for product, design, engineering, and QA teams building pixel-perfect web and mobile experiences.</p>
            <nav className="blog-topics" aria-label="Blog topics">
              {categories.map((category) => {
                const article = blogArticles.find((item) => item.category === category)!
                return <a key={category} href={getBlogPath(article)}>{category}</a>
              })}
            </nav>
          </div>
        </section>

        <section className="blog-container blog-featured" aria-labelledby="featured-title">
          <div className="blog-featured-copy">
            <span className="blog-kicker">Featured guide · {getReadingMinutes(featuredArticle)} min read</span>
            <h2 id="featured-title"><a href={getBlogPath(featuredArticle)}>{featuredArticle.title}</a></h2>
            <p>{featuredArticle.description}</p>
            <a href={getBlogPath(featuredArticle)} className="blog-button">Explore the guide</a>
          </div>
          <div className="blog-featured-visual" aria-hidden="true">
            <div className="blog-signal-card signal-reference"><span>Reference</span><strong>Figma</strong></div>
            <div className="blog-signal-line" />
            <div className="blog-signal-card signal-result"><span>Visual QA</span><strong>97.8%</strong></div>
          </div>
        </section>

        <section className="blog-container blog-library" aria-labelledby="latest-title">
          <div className="blog-section-heading">
            <span className="blog-kicker">The library</span>
            <h2 id="latest-title">Guides for every stage of UI delivery</h2>
          </div>
          <div className="blog-grid" id="article-library">
            {blogArticles.filter((article) => article !== featuredArticle).map((article) => (
              <div key={article.slug}>
                <ArticleCard article={article} />
              </div>
            ))}
          </div>
        </section>

        <section className="blog-container blog-cta">
          <span className="blog-kicker">Move from opinion to evidence</span>
          <h2>Compare the interface you built with the design you approved.</h2>
          <p>Inspect split views, overlays, heatmaps, accuracy scores, and reports in one visual QA workflow.</p>
          <a href="/compare" className="blog-button">Start a comparison</a>
        </section>
      </main>
    </BlogLayout>
  )
}
