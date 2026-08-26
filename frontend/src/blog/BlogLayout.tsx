import { useEffect, useState, type ReactNode } from 'react'
import { Moon, Sun } from 'lucide-react'
import './blog.css'

interface BlogLayoutProps {
  children: ReactNode
  activePage?: 'blog' | 'marketing'
}

type BlogTheme = 'light' | 'dark'
const THEME_STORAGE_KEY = 'pixel_perfect_portfolio_theme'

export default function BlogLayout({ children, activePage = 'blog' }: BlogLayoutProps) {
  const [theme, setTheme] = useState<BlogTheme>('light')
  const [isScrolled, setIsScrolled] = useState(false)

  useEffect(() => {
    try {
      const storedTheme = localStorage.getItem(THEME_STORAGE_KEY)
      if (storedTheme === 'light' || storedTheme === 'dark') setTheme(storedTheme)
    } catch {
      // Keep the light default when storage is unavailable.
    }

    const handleScroll = () => setIsScrolled(window.scrollY > 12)
    handleScroll()
    window.addEventListener('scroll', handleScroll, { passive: true })
    return () => window.removeEventListener('scroll', handleScroll)
  }, [])

  const toggleTheme = () => {
    setTheme((currentTheme) => {
      const nextTheme = currentTheme === 'light' ? 'dark' : 'light'
      try {
        localStorage.setItem(THEME_STORAGE_KEY, nextTheme)
      } catch {
        // Theme switching still works when storage is unavailable.
      }
      return nextTheme
    })
  }

  return (
    <div className={`blog-shell theme-${theme}`}>
      <header className={`blog-header ${isScrolled ? 'is-scrolled' : ''}`}>
        <div className="blog-container blog-header-inner">
          <a href="/" className="blog-brand" aria-label="Pixel Perfect UI home">
            <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" width="200" height="44" />
          </a>
          <nav className="blog-nav" aria-label="Primary navigation">
            <a href="/pixel-perfect-ui-testing">UI Testing</a>
            <a href="/figma-to-website-comparison">Figma Comparison</a>
            <a href="/visual-regression-testing">Visual Regression</a>
            <a href="/#pricing">Pricing</a>
            <a href="/blog" aria-current={activePage === 'blog' ? 'page' : undefined}>Blog</a>
          </nav>
          <div className="blog-nav-actions">
            <button
              type="button"
              className="blog-theme-toggle"
              onClick={toggleTheme}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? <Moon size={14} /> : <Sun size={14} />}
              <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
            </button>
            <a href="/login" className="blog-login-link">Log in</a>
            <a href="/#pricing" className="blog-button blog-nav-cta">Start for Free</a>
          </div>
        </div>
      </header>
      {children}
      <footer className="blog-footer">
        <div className="blog-container blog-footer-inner">
          <div>
            <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" width="200" height="44" />
            <p>Clearer visual QA for websites and mobile apps.</p>
          </div>
          <div className="blog-footer-links">
            <a href="/">Product</a>
            <a href="/use-cases">Use Cases</a>
            <a href="/blog">Blog</a>
            <a href="mailto:support.pixelperfectui@gmail.com?subject=Pixel%20Perfect%20UI%20Support">Support</a>
          </div>
        </div>
      </footer>
    </div>
  )
}
