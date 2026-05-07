import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Layers,
  Code,
  Shield,
  Target,
  Star,
  Plus,
  Check,
  Sparkles,
  Zap,
  Timer,
  ScanSearch,
  MessageSquare,
  Gauge,
  Eye,
  Bot,
  Sun,
  Moon,
  Settings,
  LogOut,
  type LucideIcon,
} from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import ProfilePage from './ProfilePage'
import './portfolio.css'

type ViewMode = 'overlay' | 'split' | 'pixel-diff' | 'side-by-side'
type BillingPeriod = 'monthly' | 'annually'
type PortfolioTheme = 'light' | 'dark'
type HeroPreviewMode = 'overlay' | 'split' | 'pixel-diff' | 'side-by-side'

const PORTFOLIO_THEME_STORAGE_KEY = 'pixel_perfect_portfolio_theme'

interface RoleCard {
  icon: LucideIcon
  role: string
  pain: string
  feature: string
}

interface PricingPlan {
  name: string
  monthly: string
  annually: string
  subtitle: string
  features: string[]
  cta: string
  highlighted?: boolean
  badge?: string
}

const roleCards: RoleCard[] = [
  {
    icon: Layers,
    role: 'UI Designers',
    pain: 'Validate implementation fidelity without endless back-and-forth.',
    feature: 'Confirm final UI matches Figma before handoff is done.',
  },
  {
    icon: Code,
    role: 'Frontend Developers',
    pain: 'Debug CSS faster with heatmaps, mismatch regions, and a detailed report.',
    feature: 'Compare staging vs design after refactors or responsive changes.',
  },
  {
    icon: Shield,
    role: 'QA / SQA Teams',
    pain: 'Catch regressions visually during release cycles.',
    feature: 'Keep a repeatable record with PDF and HTML reports for approvals.',
  },
  {
    icon: Target,
    role: 'Product Managers',
    pain: 'Reduce rework and review cycles by making UI correctness measurable.',
    feature: 'Track improvements over time using history and comparison counts.',
  },
]

const viewTabs: Array<{ id: ViewMode; label: string; description: string }> = [
  {
    id: 'split',
    label: 'Split View',
    description:
      'Drag the divider to quickly compare UI sections and spot typography or spacing differences.',
  },
  {
    id: 'side-by-side',
    label: 'Side-by-Side',
    description:
      'Full-panel comparison for quick layout, structure, and typography review.',
  },
  {
    id: 'overlay',
    label: 'Overlay View',
    description:
      'Use the opacity slider to spot layout drift, spacing gaps, and color shifts.',
  },
  {
    id: 'pixel-diff',
    label: 'Pixel Diff / Heatmap',
    description:
      'Every pixel difference rendered as an intensity heatmap. Critical regions glow red. Minor diffs show in amber.',
  },
]

const pricingPlans: PricingPlan[] = [
  {
    name: 'Free',
    monthly: '$0',
    annually: '$0',
    subtitle: 'Solo designers getting started',
    features: [
      '5 comparisons/month',
      'All 4 view modes',
      'PDF report download',
      'Comparison history (last 5 runs)',
      'Email support',
    ],
    cta: 'Get Started Free',
  },
  {
    name: 'Pro',
    monthly: '$29',
    annually: '$23',
    subtitle: 'Freelancers and individual contributors',
    features: [
      'Unlimited comparisons',
      'All 4 view modes',
      'PDF + HTML reports',
      'Full comparison history',
      'Priority email support',
      'Tolerance controls + mismatch clustering',
    ],
    cta: 'Start Pro',
    highlighted: true,
    badge: 'Most Popular',
  },
  {
    name: 'Team',
    monthly: '$99',
    annually: '$79',
    subtitle: 'Design + dev teams and QA workflows',
    features: [
      'Everything in Pro',
      'Up to 10 team members',
      'Shared history and reports',
      'Figma OAuth team auth',
      'Dedicated support',
    ],
    cta: 'Get Team Access',
  },
]

const faqItems = [
  {
    question: 'How accurate is the pixel comparison?',
    answer:
      'Pixel Perfect UI uses sub-pixel rendering comparison with configurable tolerance controls to reduce false positives from anti-aliasing and font rendering differences. The Accuracy score reflects matched pixels across the compared viewport.',
  },
  {
    question: 'What image formats and sources are supported?',
    answer:
      'We support any publicly accessible website URL. Figma designs are fetched directly via Figma OAuth or Personal Access Token with automatic node and frame extraction from the URL.',
  },
  {
    question: 'How does the Figma integration work?',
    answer:
      'Connect via Figma OAuth for one-click auth or use a Personal Access Token manually. Both methods fetch frame data securely without storing your credentials.',
  },
  {
    question: 'What browsers and environments are supported?',
    answer:
      'The comparison tool works in modern browsers. Website captures are rendered in headless Chromium at your selected viewport for consistent results.',
  },
]

const painPoints = [
  {
    icon: Timer,
    title: 'Manual QA Takes Forever',
    description: 'Teams lose hours per sprint comparing screenshots pixel by pixel.',
    impact: 'Time wasted',
  },
  {
    icon: ScanSearch,
    title: 'Mismatches Go Unnoticed',
    description: 'Subtle drift compounds until the final UI feels inconsistent.',
    impact: 'Quality suffers',
  },
  {
    icon: MessageSquare,
    title: 'Endless Back-and-Forth',
    description: 'Design, dev, and QA loops repeat without a single visual source of truth.',
    impact: 'Trust erodes',
  },
]

const stats = [
  {
    icon: Gauge,
    value: '10x',
    label: 'Faster Detection',
    description: 'vs manual screenshot review',
  },
  {
    icon: Eye,
    value: '4 Views',
    label: 'Comparison Modes',
    description: 'Overlay, Split, Heatmap, Side-by-Side',
  },
  {
    icon: Bot,
    value: '100%',
    label: 'Automated',
    description: 'No plugins, no manual screenshots',
  },
]

function PortfolioLandingPage() {
  const { user, isAuthenticated, logout } = useAuth()
  const navigate = useNavigate()
  const [isScrolled, setIsScrolled] = useState(false)
  const [viewMode, setViewMode] = useState<ViewMode>('split')
  const [sectionSplitPosition, setSectionSplitPosition] = useState(50)
  const [isSectionSplitDragging, setIsSectionSplitDragging] = useState(false)
  const [heroPreviewMode, setHeroPreviewMode] = useState<HeroPreviewMode>('pixel-diff')
  const [billingPeriod, setBillingPeriod] = useState<BillingPeriod>('monthly')
  const [openFaqIndex, setOpenFaqIndex] = useState<number | null>(null)
  const [heroSplitPosition, setHeroSplitPosition] = useState(50)
  const [isHeroSplitDragging, setIsHeroSplitDragging] = useState(false)
  const heroSplitRef = useRef<HTMLDivElement | null>(null)
  const sectionSplitRef = useRef<HTMLDivElement | null>(null)
  const [theme, setTheme] = useState<PortfolioTheme>(() => {
    try {
      const stored = localStorage.getItem(PORTFOLIO_THEME_STORAGE_KEY)
      if (stored === 'dark' || stored === 'light') {
        return stored
      }
    } catch {
      // Ignore localStorage read failures.
    }
    return 'light'
  })
  const [showProfile, setShowProfile] = useState(false)

  const getInitials = () => {
    if (user?.full_name) {
      return user.full_name
        .split(' ')
        .map((name) => name[0])
        .join('')
        .toUpperCase()
        .slice(0, 2)
    }
    return user?.email?.[0]?.toUpperCase() || 'U'
  }

  useEffect(() => {
    try {
      localStorage.setItem(PORTFOLIO_THEME_STORAGE_KEY, theme)
    } catch {
      // Ignore localStorage write failures.
    }
  }, [theme])

  useEffect(() => {
    const stopDragging = () => setIsHeroSplitDragging(false)
    window.addEventListener('mouseup', stopDragging)
    window.addEventListener('touchend', stopDragging)

    return () => {
      window.removeEventListener('mouseup', stopDragging)
      window.removeEventListener('touchend', stopDragging)
    }
  }, [])

  useEffect(() => {
    const stopDragging = () => setIsSectionSplitDragging(false)
    window.addEventListener('mouseup', stopDragging)
    window.addEventListener('touchend', stopDragging)

    return () => {
      window.removeEventListener('mouseup', stopDragging)
      window.removeEventListener('touchend', stopDragging)
    }
  }, [])

  const updateHeroSplitFromClientX = (clientX: number) => {
    const container = heroSplitRef.current
    if (!container) return

    const rect = container.getBoundingClientRect()
    const x = clientX - rect.left
    const percentage = Math.max(10, Math.min(90, (x / rect.width) * 100))
    setHeroSplitPosition(percentage)
  }

  const updateSectionSplitFromClientX = (clientX: number) => {
    const container = sectionSplitRef.current
    if (!container) return

    const rect = container.getBoundingClientRect()
    const x = clientX - rect.left
    const percentage = Math.max(10, Math.min(90, (x / rect.width) * 100))
    setSectionSplitPosition(percentage)
  }

  useEffect(() => {
    const handleScroll = () => {
      setIsScrolled(window.scrollY > 24)
    }

    handleScroll()
    window.addEventListener('scroll', handleScroll)

    return () => {
      window.removeEventListener('scroll', handleScroll)
    }
  }, [])

  useEffect(() => {
    const scrollToHashSection = () => {
      const hash = window.location.hash
      if (!hash) return

      const target = document.querySelector(hash)
      if (!target) return

      target.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }

    // Run once on mount (supports direct visits like /#pricing)
    const initialTimer = window.setTimeout(scrollToHashSection, 120)

    // Also handle hash updates while staying on the same page
    window.addEventListener('hashchange', scrollToHashSection)

    return () => {
      window.clearTimeout(initialTimer)
      window.removeEventListener('hashchange', scrollToHashSection)
    }
  }, [])

  const activeView = viewTabs.find((tab) => tab.id === viewMode)

  const handleGetStartedClick = () => {
    if (isAuthenticated) {
      navigate('/compare')
      return
    }
    navigate('/login')
  }

  const renderViewPreview = () => {
    if (viewMode === 'overlay') {
      return (
        <div className="view-preview view-preview-overlay">
          <div className="panel figma-panel">Figma Layer</div>
          <div className="panel website-panel">Website Layer</div>
          <div className="overlay-slider" />
        </div>
      )
    }

    if (viewMode === 'split') {
      return (
        <div
          ref={sectionSplitRef}
          className="view-preview view-preview-split"
          style={{ gridTemplateColumns: `${sectionSplitPosition}% 2px ${100 - sectionSplitPosition}%` }}
          onMouseMove={(event) => {
            if (!isSectionSplitDragging) return
            updateSectionSplitFromClientX(event.clientX)
          }}
          onTouchMove={(event) => {
            if (!isSectionSplitDragging || event.touches.length === 0) return
            updateSectionSplitFromClientX(event.touches[0].clientX)
          }}
        >
          <div className="split-pane">Figma</div>
          <div
            className="split-divider"
            onMouseDown={(event) => {
              event.preventDefault()
              setIsSectionSplitDragging(true)
            }}
            onTouchStart={(event) => {
              event.preventDefault()
              setIsSectionSplitDragging(true)
              if (event.touches.length > 0) {
                updateSectionSplitFromClientX(event.touches[0].clientX)
              }
            }}
          >
            <span className="split-handle" aria-hidden="true" />
          </div>
          <div className="split-pane">Website</div>
        </div>
      )
    }

    if (viewMode === 'side-by-side') {
      return (
        <div className="view-preview view-preview-side">
          <div className="side-card">
            <span>Figma Design</span>
            <div className="side-card-box" />
          </div>
          <div className="side-card">
            <span>Live Website</span>
            <div className="side-card-box" />
          </div>
        </div>
      )
    }

    return (
      <div className="view-preview view-preview-heatmap">
        <div className="heatmap-glow critical" />
        <div className="heatmap-glow warning" />
        <div className="heatmap-glow major" />
        <p>Intensity heatmap of visual mismatches</p>
      </div>
    )
  }

  const renderHeroPreview = () => {
    if (heroPreviewMode === 'overlay') {
      return (
        <div className="browser-demo browser-demo-overlay">
          <div className="overlay-layer figma">Figma Layer</div>
          <div className="overlay-layer website">Website Layer</div>
          <div className="overlay-divider" />
        </div>
      )
    }

    if (heroPreviewMode === 'split') {
      return (
        <div
          ref={heroSplitRef}
          className="browser-demo browser-demo-split"
          style={{ gridTemplateColumns: `${heroSplitPosition}% 2px ${100 - heroSplitPosition}%` }}
          onMouseMove={(event) => {
            if (!isHeroSplitDragging) return
            updateHeroSplitFromClientX(event.clientX)
          }}
          onTouchMove={(event) => {
            if (!isHeroSplitDragging || event.touches.length === 0) return
            updateHeroSplitFromClientX(event.touches[0].clientX)
          }}
        >
          <div className="split-pane">Figma</div>
          <div
            className="split-divider"
            onMouseDown={(event) => {
              event.preventDefault()
              setIsHeroSplitDragging(true)
            }}
            onTouchStart={(event) => {
              event.preventDefault()
              setIsHeroSplitDragging(true)
              if (event.touches.length > 0) {
                updateHeroSplitFromClientX(event.touches[0].clientX)
              }
            }}
          >
            <span className="split-handle" aria-hidden="true" />
          </div>
          <div className="split-pane">Website</div>
        </div>
      )
    }

    if (heroPreviewMode === 'pixel-diff') {
      return (
        <div className="browser-demo browser-demo-heatmap">
          <div className="heatmap-glow critical" />
          <div className="heatmap-glow warning" />
          <div className="heatmap-glow major" />
          <p>Intensity heatmap of visual mismatches</p>
        </div>
      )
    }

    if (heroPreviewMode === 'side-by-side') {
      return (
        <div className="browser-split-view">
          <div className="browser-panel">
            <p>Figma Design</p>
            <div className="panel-card figma" />
          </div>
          <div className="browser-panel">
            <p>Live Website</p>
            <div className="panel-card website">
              <span className="heat one" />
              <span className="heat two" />
              <span className="heat three" />
            </div>
          </div>
        </div>
      )
    }

    return null
  }

  return (
    <div className={`portfolio-page ${theme === 'dark' ? 'theme-dark' : 'theme-light'}`}>
      <header className={`portfolio-nav ${isScrolled ? 'is-scrolled' : ''}`}>
        <div className="portfolio-container portfolio-nav-inner">
          <a href="#top" className="portfolio-logo-link" aria-label="Pixel Perfect UI home">
            <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" className="portfolio-logo" />
          </a>

          <nav className="portfolio-nav-links" aria-label="Primary">
            <a href="#features">Features</a>
            <a href="#pricing">Pricing</a>
            <a href="#docs">Docs</a>
            <a href="#changelog">Changelog</a>
            {isAuthenticated && (
              <Link to="/compare">Compare</Link>
            )}
          </nav>

          <div className="portfolio-nav-actions">
            <button
              type="button"
              className="portfolio-theme-toggle"
              onClick={() => setTheme((prev) => (prev === 'light' ? 'dark' : 'light'))}
              aria-label={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
              title={`Switch to ${theme === 'light' ? 'dark' : 'light'} theme`}
            >
              {theme === 'light' ? <Moon size={14} /> : <Sun size={14} />}
              <span>{theme === 'light' ? 'Dark' : 'Light'}</span>
            </button>
            {isAuthenticated && user ? (
              <>
                <button type="button" className="portfolio-user-chip" onClick={() => setShowProfile(true)}>
                  <span className="portfolio-user-avatar">{getInitials()}</span>
                  <span className="portfolio-user-meta">
                    <span className="portfolio-user-name">{user.full_name || user.email.split('@')[0]}</span>
                    <span className="portfolio-user-usage">{user.comparison_used}/{user.comparison_limit} comparisons</span>
                  </span>
                  <Settings size={14} />
                </button>
                <button type="button" className="portfolio-icon-action" onClick={logout} title="Logout" aria-label="Logout">
                  <LogOut size={16} />
                </button>
              </>
            ) : (
              <>
                <Link to="/login" className="portfolio-login-link">
                  Log in
                </Link>
                <a href="#pricing" className="portfolio-btn portfolio-btn-primary">
                  Start for Free
                </a>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="portfolio-main" id="top">
        <section className="portfolio-section portfolio-hero" id="demo">
          <div className="portfolio-container">
            <div className="portfolio-eyebrow">
              <Sparkles size={16} />
              <span>Figma &lt;-&gt; Website Visual QA - Now Automated</span>
            </div>

            <h1 className="portfolio-hero-title">
              Your Website Should Match
              <br />
              Your Figma. Now It Does.
            </h1>

            <p className="portfolio-hero-subtitle">
              Catch visual mismatches before production - fast, accurate, repeatable.
              <br />
              Pixel-level diffs. Heatmaps. Severity tags. Downloadable reports.
            </p>

            <div className="portfolio-hero-actions">
              {isAuthenticated ? (
                <Link to="/compare" className="portfolio-btn portfolio-btn-primary">
                  <span>Compare Now</span>
                  <Zap size={16} />
                </Link>
              ) : (
                <a href="#pricing" className="portfolio-btn portfolio-btn-primary">
                  <span>Start for Free</span>
                  <Zap size={16} />
                </a>
              )}
              <a href="#features" className="portfolio-btn portfolio-btn-secondary">
                Watch Demo
              </a>
            </div>

            <div className="portfolio-trust-row">
              <div className="portfolio-stars" aria-label="Five stars">
                {[...Array(5)].map((_, index) => (
                  <Star key={index} size={14} fill="currentColor" />
                ))}
              </div>
              <div className="portfolio-avatars" aria-hidden="true">
                {['DL', 'MK', 'SA', 'TJ', 'RW'].map((initials) => (
                  <span key={initials}>{initials}</span>
                ))}
              </div>
              <p>Trusted by 2,400+ designers and developers</p>
            </div>

            <article className="portfolio-browser-mockup" aria-label="Pixel Perfect UI product preview">
              <div className="browser-top-bar">
                <div className="browser-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </div>
                <div className="browser-score">Accuracy Score: 73%</div>
                <div className="browser-severity-row">
                  <span className="severity critical">2 Critical</span>
                  <span className="severity major">4 Major</span>
                  <span className="severity warning">7 Warning</span>
                </div>
              </div>

              {renderHeroPreview()}

              <div className="browser-view-tabs" aria-label="View mode examples">
                <button type="button" className={heroPreviewMode === 'split' ? 'active' : ''} onClick={() => setHeroPreviewMode('split')}>
                  Split
                </button>
                <button type="button" className={heroPreviewMode === 'side-by-side' ? 'active' : ''} onClick={() => setHeroPreviewMode('side-by-side')}>
                  Side-by-Side
                </button>
                <button type="button" className={heroPreviewMode === 'overlay' ? 'active' : ''} onClick={() => setHeroPreviewMode('overlay')}>
                  Overlay
                </button>
                <button type="button" className={heroPreviewMode === 'pixel-diff' ? 'active' : ''} onClick={() => setHeroPreviewMode('pixel-diff')}>
                  Pixel Diff
                </button>
              </div>
            </article>
          </div>
        </section>

        <section className="portfolio-logo-strip" aria-label="Used by teams">
          <div className="portfolio-container">
            <p>Used by teams at</p>
            <div className="portfolio-logo-list">
              {['Company A', 'Company B', 'Company C', 'Company D', 'Company E', 'Company F'].map((company) => (
                <span key={company}>{company}</span>
              ))}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-problem">
          <div className="portfolio-container">
            <div className="portfolio-section-heading">
              <span className="portfolio-kicker">The Problem</span>
              <h2>Design drift is invisible until it ships.</h2>
              <p>
                Spacing moves. Colors shift. Typography drifts. By the time a mismatch reaches production,
                trust between design and dev is already eroded.
              </p>
            </div>

            <div className="portfolio-problem-grid">
              {painPoints.map((item) => {
                const Icon = item.icon
                return (
                  <article key={item.title} className="portfolio-panel pain-card">
                    <Icon size={18} aria-hidden="true" />
                    <h3>{item.title}</h3>
                    <p>{item.description}</p>
                    <span>{item.impact}</span>
                  </article>
                )
              })}
            </div>

            <div className="portfolio-stats-grid">
              {stats.map((item) => {
                const Icon = item.icon
                return (
                  <article key={item.label} className="portfolio-panel stat-card">
                    <div className="stat-top-row">
                      <Icon size={20} aria-hidden="true" />
                      <strong>{item.value}</strong>
                    </div>
                    <h3>{item.label}</h3>
                    <p>{item.description}</p>
                  </article>
                )
              })}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-modes" id="features">
          <div className="portfolio-container">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">Visual Review Modes</span>
              <h2>Four ways to see every difference.</h2>
            </div>

            <div className="portfolio-mode-tabs" role="tablist" aria-label="Comparison modes">
              {viewTabs.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={viewMode === tab.id}
                  className={viewMode === tab.id ? 'active' : ''}
                  onClick={() => setViewMode(tab.id)}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="portfolio-panel portfolio-mode-panel" role="tabpanel">
              {renderViewPreview()}
              <p>{activeView?.description}</p>
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-accuracy" id="docs">
          <div className="portfolio-container portfolio-two-column">
            <article className="portfolio-panel accuracy-panel">
              <div className="accuracy-badge">Accuracy: 73%</div>
              <div className="accuracy-issues">
                <div className="issue-row critical">
                  <span>Critical</span>
                  <p>Button padding is 12px, should be 16px</p>
                </div>
                <div className="issue-row major">
                  <span>Major</span>
                  <p>Heading font-size is 22px, should be 24px</p>
                </div>
                <div className="issue-row warning">
                  <span>Warning</span>
                  <p>Border color is #E0E0E0, should be #D4D4D4</p>
                </div>
              </div>
            </article>

            <div className="portfolio-accuracy-copy">
              <span className="portfolio-kicker">Scoring & Issue Detection</span>
              <h2>Know exactly what&apos;s wrong - and how wrong.</h2>
              <p>
                Every comparison returns an Accuracy score plus a prioritized issue list tagged Critical,
                Major, or Warning. Each issue includes the exact element, measured value, and target value.
              </p>
              <div className="portfolio-pill-row">
                {['Accuracy %', 'Mismatch Clustering', 'Tolerance Controls', 'Detailed Issue List'].map((item) => (
                  <span key={item}>{item}</span>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-steps" id="how-it-works">
          <div className="portfolio-container">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">How It Works</span>
              <h2>From Figma URL to full report in under a minute.</h2>
            </div>

            <div className="step-line" aria-hidden="true" />
            <div className="portfolio-steps-grid">
              {[
                {
                  title: 'Paste your Figma URL',
                  description: 'Pixel Perfect UI auto-extracts the node or frame ID. Edit if needed.',
                },
                {
                  title: 'Connect your Figma account',
                  description: 'OAuth (recommended) or Personal Access Token - secure either way.',
                },
                {
                  title: 'Paste your website URL',
                  description: 'Use a live page, staging URL, or any public web address.',
                },
                {
                  title: 'Run the comparison',
                  description: 'Initialize, fetch Figma data, capture screenshot, and generate diff.',
                },
                {
                  title: 'Review your results',
                  description: 'See score, severity-tagged issues, and downloadable PDF/HTML reports.',
                },
              ].map((item, index) => (
                <article key={item.title} className="step-card">
                  <span>{index + 1}</span>
                  <h3>{item.title}</h3>
                  <p>{item.description}</p>
                </article>
              ))}
            </div>

            <div className="portfolio-centered-cta">
              <Link to="/login" className="portfolio-btn portfolio-btn-primary">
                Try It Now - It&apos;s Free
              </Link>
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-roles">
          <div className="portfolio-container">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">Who It&apos;s For</span>
              <h2>One tool. Every stakeholder.</h2>
            </div>

            <div className="portfolio-role-grid">
              {roleCards.map((card) => {
                const Icon = card.icon
                return (
                  <article key={card.role} className="portfolio-panel role-card">
                    <Icon size={24} aria-hidden="true" />
                    <h3>{card.role}</h3>
                    <p>{card.pain}</p>
                    <strong>{card.feature}</strong>
                  </article>
                )
              })}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-reports" id="changelog">
          <div className="portfolio-container portfolio-two-column reverse-on-mobile">
            <article className="portfolio-panel history-panel">
              <input type="text" aria-label="Search history" placeholder="Search by URL or project..." />
              <div className="history-list">
                {[
                  { project: 'Homepage Redesign', url: 'mysite.com', date: 'Mar 28, 2026', score: 92 },
                  { project: 'Product Page v2', url: 'mysite.com/product', date: 'Mar 25, 2026', score: 78 },
                  { project: 'Checkout Flow', url: 'mysite.com/checkout', date: 'Mar 20, 2026', score: 64 },
                ].map((row) => (
                  <div key={row.project} className="history-item">
                    <div>
                      <h4>{row.project}</h4>
                      <p>{row.url}</p>
                    </div>
                    <div className="history-item-right">
                      <time>{row.date}</time>
                      <span className={`score ${row.score >= 90 ? 'good' : row.score >= 70 ? 'mid' : 'low'}`}>
                        {row.score}%
                      </span>
                      <button type="button">Restore</button>
                    </div>
                  </div>
                ))}
              </div>
            </article>

            <div className="portfolio-report-copy">
              <span className="portfolio-kicker">Reports & History</span>
              <h2>Every comparison. Always on record.</h2>
              <p>
                Download a PDF summary or a full interactive HTML report to share with your team,
                attach to Jira, or include in QA sign-off. Every run is saved in Comparison History
                for fast search and restore.
              </p>
              <div className="portfolio-pill-row">
                {['PDF Report', 'HTML Report', 'Comparison History', 'Search & Restore'].map((item) => (
                  <span key={item}>{item}</span>
                ))}
              </div>
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-testimonials">
          <div className="portfolio-container">
            <div className="portfolio-stars" aria-hidden="true">
              {[...Array(5)].map((_, index) => (
                <Star key={index} size={18} fill="currentColor" />
              ))}
            </div>

            <blockquote>
              We used to spend 2 hours per sprint manually checking Figma vs staging. Now it&apos;s a
              3-minute automated run. The heatmap alone has saved us from 10+ production bugs.
            </blockquote>
            <p className="portfolio-quote-author">- Jamie Owusu, Senior Frontend Engineer at Lattice</p>

            <div className="portfolio-secondary-quotes">
              {[
                {
                  quote: 'Saves hours every week. A game changer for our design system.',
                  name: 'Alex Chen',
                  role: 'Design Lead',
                },
                {
                  quote: 'Finally, a way to make pixel-perfect actually pixel-perfect.',
                  name: 'Sarah Kim',
                  role: 'Product Designer',
                },
                {
                  quote: 'The accuracy score makes QA and release reviews much faster.',
                  name: 'Marcus Liu',
                  role: 'QA Engineer',
                },
              ].map((item) => (
                <article key={item.name} className="portfolio-panel mini-quote-card">
                  <div className="quote-avatar" aria-hidden="true">
                    {item.name
                      .split(' ')
                      .map((name) => name[0])
                      .join('')}
                  </div>
                  <p>&quot;{item.quote}&quot;</p>
                  <strong>{item.name}</strong>
                  <span>{item.role}</span>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-pricing" id="pricing">
          <div className="portfolio-container">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">Pricing</span>
              <h2>Start free. Scale when you&apos;re ready.</h2>
            </div>

            <div className="portfolio-billing-toggle" role="group" aria-label="Billing period">
              <button
                type="button"
                className={billingPeriod === 'monthly' ? 'active' : ''}
                onClick={() => setBillingPeriod('monthly')}
              >
                Monthly
              </button>
              <button
                type="button"
                className={billingPeriod === 'annually' ? 'active' : ''}
                onClick={() => setBillingPeriod('annually')}
              >
                Annually - Save 20%
              </button>
            </div>

            <div className="portfolio-pricing-grid">
              {pricingPlans.map((plan) => (
                <article
                  key={plan.name}
                  className={`portfolio-panel pricing-card ${plan.highlighted ? 'highlighted' : ''}`}
                >
                  {plan.badge && <span className="plan-badge">{plan.badge}</span>}

                  <h3>{plan.name}</h3>
                  <div className="plan-price-row">
                    <strong>{billingPeriod === 'monthly' ? plan.monthly : plan.annually}</strong>
                    <span>/mo</span>
                  </div>
                  <p className="plan-subtitle">{plan.subtitle}</p>

                  <ul>
                    {plan.features.map((feature) => (
                      <li key={feature}>
                        <Check size={14} />
                        <span>{feature}</span>
                      </li>
                    ))}
                  </ul>

                  <button type="button" className="plan-cta" onClick={handleGetStartedClick}>
                    {plan.cta}
                  </button>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-faq">
          <div className="portfolio-container portfolio-faq-inner">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">FAQ</span>
              <h2>Straight answers.</h2>
            </div>

            <div className="portfolio-faq-list">
              {faqItems.map((item, index) => {
                const isOpen = openFaqIndex === index

                return (
                  <article key={item.question} className={`faq-item ${isOpen ? 'open' : ''}`}>
                    <button
                      type="button"
                      onClick={() => setOpenFaqIndex(isOpen ? null : index)}
                      aria-expanded={isOpen}
                    >
                      <span>{item.question}</span>
                      <Plus size={18} />
                    </button>
                    {isOpen && <p>{item.answer}</p>}
                  </article>
                )
              })}
            </div>
          </div>
        </section>

        <section className="portfolio-final-cta">
          <div className="portfolio-container portfolio-final-cta-inner">
            <h2>
              Stop Guessing.
              <br />
              Start Shipping Pixel-Perfect UI.
            </h2>
            <p>No credit card required - Free plan available - Cancel anytime</p>
            <div className="portfolio-final-actions">
              {isAuthenticated ? (
                <Link to="/compare" className="portfolio-btn portfolio-btn-inverted">
                  Compare Now
                </Link>
              ) : (
                <Link to="/login" className="portfolio-btn portfolio-btn-inverted">
                  Get Started - It&apos;s Free
                </Link>
              )}
              <a href="#how-it-works">See how it works</a>
            </div>
          </div>
        </section>
      </main>

      <footer className="portfolio-footer" id="contact">
        <div className="portfolio-container">
          <div className="portfolio-footer-grid">
            <div>
              <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" className="portfolio-footer-logo" />
              <p>Automated visual QA for Figma and websites.</p>
              <div className="portfolio-social-links">
                <a href="https://x.com" target="_blank" rel="noreferrer">
                  X
                </a>
                <a href="https://github.com" target="_blank" rel="noreferrer">
                  GitHub
                </a>
                <a href="https://linkedin.com" target="_blank" rel="noreferrer">
                  LinkedIn
                </a>
              </div>
            </div>

            <div>
              <h3>Product</h3>
              <a href="#features">Features</a>
              <a href="#pricing">Pricing</a>
              <a href="#changelog">Changelog</a>
              <a href="#how-it-works">Roadmap</a>
            </div>

            <div>
              <h3>Resources</h3>
              <a href="#docs">Docs</a>
              <a href="#how-it-works">User Manual</a>
              <a href="#changelog">Blog</a>
              <a href="#contact">Status</a>
            </div>

            <div>
              <h3>Company</h3>
              <a href="#contact">About</a>
              <a href="#contact">Privacy Policy</a>
              <a href="#contact">Terms</a>
              <a href="#contact">Contact</a>
            </div>
          </div>

          <div className="portfolio-footer-bottom">&copy; 2025 Pixel Perfect UI. All rights reserved.</div>
        </div>
      </footer>
      {showProfile && <ProfilePage onClose={() => setShowProfile(false)} />}
    </div>
  )
}

export default PortfolioLandingPage
