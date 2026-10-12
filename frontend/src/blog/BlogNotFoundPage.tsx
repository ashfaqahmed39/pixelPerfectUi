import BlogLayout from './BlogLayout'

export default function BlogNotFoundPage() {
  return (
    <BlogLayout>
      <main className="blog-container blog-not-found">
        <span className="blog-eyebrow">404 · Article not found</span>
        <h1>This visual QA note is not in the library.</h1>
        <p>Browse the journal for practical UI testing, product review, and QA guidance.</p>
        <a href="/blog" className="blog-button">Return to the blog</a>
      </main>
    </BlogLayout>
  )
}
