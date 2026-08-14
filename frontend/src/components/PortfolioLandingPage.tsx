import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import {
  Layers,
  Code,
  Shield,
  Target,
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
  ArrowRight,
  Figma,
  Globe2,
  Image,
  Smartphone,
  Upload,
  Settings,
  LogOut,
  Mail,
  X,
  CreditCard,
  Clock3,
  Video,
  type LucideIcon,
} from 'lucide-react'
import { comparisonWorkflows, faqItems, workflowSteps } from '../content/portfolioContent'
import './portfolio.css'

const ProfilePage = lazy(() => import('./ProfilePage'))

interface PortfolioUser {
  email: string
  full_name?: string
  comparison_used: number
  comparison_limit: number
}

interface PortfolioLandingPageProps {
  user?: PortfolioUser | null
  isAuthenticated?: boolean
  onLogout?: () => void
}

type ViewMode = 'overlay' | 'split' | 'pixel-diff' | 'side-by-side'
type BillingPeriod = 'monthly' | 'annually'
type PortfolioTheme = 'light' | 'dark'
const PORTFOLIO_THEME_STORAGE_KEY = 'pixel_perfect_portfolio_theme'
const PRODUCT_DEMO_VIDEO = '/assets/demo/pixel-perfect-ui-product-demo.mp4'
const PRODUCT_DEMO_THUMBNAIL = '/assets/demo/pixel-perfect-ui-product-demo-thumbnail.webp'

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
    role: 'Frontend / App Developers',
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
    monthly: '$9',
    annually: '$7',
    subtitle: 'Freelancers and individual contributors',
    features: [
      'Unlimited comparisons',
      'All 4 view modes',
      'PDF + HTML reports',
      'Full comparison history',
      'Priority email support',
      'Mismatch Evidences',
    ],
    cta: 'Start Pro',
    highlighted: true,
    badge: 'Most Popular',
  },
  {
    name: 'Team',
    monthly: '$29',
    annually: '$23',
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
    value: '6 Sources',
    label: 'Flexible Inputs',
    description: 'Figma, images, websites, and mobile apps',
  },
  {
    icon: Eye,
    value: '4 Views',
    label: 'Comparison Modes',
    description: 'Overlay, Split, Heatmap, Side-by-Side',
  },
  {
    icon: Bot,
    value: '2 Targets',
    label: 'Web + App',
    description: 'Validate browser and mobile implementations',
  },
]

const projectLogos = [
  { name: 'Vivasoft', href: 'https://vivasoftltd.com/', src: '/assets/project-logos/vivasoft.svg', className: 'vivasoft', width: 193, height: 26 },
  { name: 'Xsolla', href: 'https://xsolla.com/', src: '/assets/project-logos/xsolla.svg', className: 'xsolla', width: 171, height: 46 },
  { name: '80 Level', href: 'https://80.lv/', src: '/assets/project-logos/80-level.svg', className: 'level-80', width: 72, height: 20 },
  { name: 'Last Man Stands', href: 'https://www.lastmanstands.com/', src: '/assets/project-logos/last-man-stands.webp', srcSet: '/assets/project-logos/last-man-stands.webp 1x, /assets/project-logos/last-man-stands@2x.webp 2x', className: 'last-man-stands', width: 64, height: 64 },
]

function PortfolioLandingPage({ user = null, isAuthenticated = false, onLogout }: PortfolioLandingPageProps) {
  const [isScrolled, setIsScrolled] = useState(false)
  const [viewMode, setViewMode] = useState<ViewMode>('split')
  const [sectionSplitPosition, setSectionSplitPosition] = useState(50)
  const [isSectionSplitDragging, setIsSectionSplitDragging] = useState(false)
  const [billingPeriod, setBillingPeriod] = useState<BillingPeriod>('monthly')
  const [openFaqIndex, setOpenFaqIndex] = useState<number | null>(null)
  const sectionSplitRef = useRef<HTMLDivElement | null>(null)
  const demoFrameRef = useRef<HTMLElement | null>(null)
  const demoVideoRef = useRef<HTMLVideoElement | null>(null)
  const [isDemoPlaying, setIsDemoPlaying] = useState(false)
  const [demoVideoFailed, setDemoVideoFailed] = useState(false)
  const [theme, setTheme] = useState<PortfolioTheme>('light')
  const hasLoadedTheme = useRef(false)
  const [showProfile, setShowProfile] = useState(false)
  const [selectedAccessPlan, setSelectedAccessPlan] = useState<PricingPlan | null>(null)
  const accessDialogRef = useRef<HTMLDivElement | null>(null)

  const getInitials = () => {
    if (user?.full_name) {
      return user.full_name.split(' ').map((name) => name[0]).join('').toUpperCase().slice(0, 2)
    }
    return user?.email?.[0]?.toUpperCase() || 'U'
  }

  useEffect(() => {
    if (!hasLoadedTheme.current) {
      hasLoadedTheme.current = true
      try {
        const stored = localStorage.getItem(PORTFOLIO_THEME_STORAGE_KEY)
        if (stored === 'dark' || stored === 'light') setTheme(stored)
      } catch {
        // Ignore localStorage read failures.
      }
      return
    }
    try {
      localStorage.setItem(PORTFOLIO_THEME_STORAGE_KEY, theme)
    } catch {
      // Ignore localStorage write failures.
    }
  }, [theme])

  useEffect(() => {
    if (!selectedAccessPlan) return

    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    accessDialogRef.current?.focus()

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setSelectedAccessPlan(null)
    }

    window.addEventListener('keydown', handleKeyDown)
    return () => {
      window.removeEventListener('keydown', handleKeyDown)
      document.body.style.overflow = previousOverflow
    }
  }, [selectedAccessPlan])

  useEffect(() => {
    const stopDragging = () => setIsSectionSplitDragging(false)
    window.addEventListener('mouseup', stopDragging)
    window.addEventListener('touchend', stopDragging)

    return () => {
      window.removeEventListener('mouseup', stopDragging)
      window.removeEventListener('touchend', stopDragging)
    }
  }, [])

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

  const handlePlanCta = (plan: PricingPlan) => {
    if (plan.name === 'Free') {
      window.location.assign('/login')
      return
    }

    setSelectedAccessPlan(plan)
  }

  const accessEmailHref = selectedAccessPlan
    ? `mailto:support.pixelperfectui@gmail.com?subject=${encodeURIComponent(`Pixel Perfect UI ${selectedAccessPlan.name} Access Inquiry`)}&body=${encodeURIComponent(`Hello Pixel Perfect UI Team,\n\nI am interested in getting access to the ${selectedAccessPlan.name} plan (${billingPeriod} billing).\n\nPlease share the available payment options and the steps required to activate my account.\n\nMy questions or requirements:\n[Please add any details here]\n\nThank you.`)}`
    : ''

  const renderViewPreview = () => {
    if (viewMode === 'overlay') {
      return (
        <div className="view-preview view-preview-overlay">
          <div className="panel figma-panel">Reference Design</div>
          <div className="panel website-panel">Implementation</div>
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
          <div className="split-pane">Reference</div>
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
          <div className="split-pane">Website or App</div>
        </div>
      )
    }

    if (viewMode === 'side-by-side') {
      return (
        <div className="view-preview view-preview-side">
          <div className="side-card">
            <span>Reference Design</span>
            <div className="side-card-box" />
          </div>
          <div className="side-card">
            <span>Website or App</span>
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

  const playDemoVideo = () => {
    const video = demoVideoRef.current
    if (!video) return
    setDemoVideoFailed(false)
    setIsDemoPlaying(true)
    void video.play().catch(() => {
      setIsDemoPlaying(false)
      setDemoVideoFailed(true)
    })
  }

  return (
    <div className={`portfolio-page ${theme === 'dark' ? 'theme-dark' : 'theme-light'}`}>
      <header className={`portfolio-nav ${isScrolled ? 'is-scrolled' : ''}`}>
        <div className="portfolio-container portfolio-nav-inner">
          <a href="#top" className="portfolio-logo-link" aria-label="Pixel Perfect UI home">
            <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" width="200" height="44" className="portfolio-logo" />
          </a>

          <nav className="portfolio-nav-links" aria-label="Primary">
            <a href="#features">Features</a>
            <a href="#pricing">Pricing</a>
            <a href="#how-it-works">How It Works</a>
            <a href="/blog">Blog</a>
            <a href="#faq">FAQ</a>
            {isAuthenticated && <a href="/compare">Compare</a>}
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
                <button type="button" className="portfolio-icon-action" onClick={onLogout} title="Logout" aria-label="Logout">
                  <LogOut size={16} />
                </button>
              </>
            ) : (
              <>
                <a href="/login" className="portfolio-login-link">Log in</a>
                <a href="#pricing" className="portfolio-btn portfolio-btn-primary">Start for Free</a>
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
              <span>Visual QA for Web &amp; Apps</span>
            </div>

            <h1 className="portfolio-hero-title">
              Match Every UI to Design
              <br />
              Deliver Pixel Perfect.
            </h1>

            <p className="portfolio-hero-subtitle">
              Compare Figma or image designs with websites and mobile apps.
              <br />
              Spot visual differences with heatmaps, scores, and reports.
            </p>

            <div className="portfolio-hero-actions">
              <a href="/compare" className="portfolio-btn portfolio-btn-primary">
                <span>Compare Now</span>
                <Zap size={16} />
              </a>
              <a
                href="#product-demo"
                className="portfolio-btn portfolio-btn-secondary"
                onClick={() => window.setTimeout(() => demoFrameRef.current?.focus(), 450)}
              >
                Watch Demo
              </a>
            </div>

            <article
              ref={demoFrameRef}
              id="product-demo"
              className="portfolio-browser-mockup portfolio-video-showcase"
              aria-label="Pixel Perfect UI product demonstration"
              tabIndex={-1}
            >
              <div className="browser-top-bar">
                <div className="browser-dots" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                </div>
                <div className="video-browser-title">
                  <Video size={14} aria-hidden="true" />
                  <span>Pixel Perfect UI · Product walkthrough</span>
                </div>
                <div className="video-browser-status">
                  <span aria-hidden="true" />
                  Product demo
                </div>
              </div>

              <div className={`portfolio-video-stage ${isDemoPlaying ? 'is-playing' : ''}`}>
                <video
                  ref={demoVideoRef}
                  src={PRODUCT_DEMO_VIDEO}
                  poster={PRODUCT_DEMO_THUMBNAIL}
                  preload="metadata"
                  playsInline
                  controls={isDemoPlaying}
                  aria-label="Pixel Perfect UI product walkthrough video"
                  onEnded={() => setIsDemoPlaying(false)}
                  onError={() => {
                    setIsDemoPlaying(false)
                    setDemoVideoFailed(true)
                  }}
                />

                {!isDemoPlaying && !demoVideoFailed && (
                  <button type="button" className="portfolio-video-poster" onClick={playDemoVideo} aria-label="Play Pixel Perfect UI product walkthrough">
                    <span className="portfolio-visually-hidden">Play Pixel Perfect UI product walkthrough</span>
                  </button>
                )}

                {demoVideoFailed && (
                  <div className="portfolio-video-fallback" role="status">
                    <Video size={28} aria-hidden="true" />
                    <strong>The product walkthrough is being prepared.</strong>
                    <p>Explore Pixel Perfect UI now, or return when the demo video is available.</p>
                    <a href="/compare" className="portfolio-btn portfolio-btn-primary">Try Pixel Perfect UI</a>
                  </div>
                )}
              </div>
            </article>
          </div>
        </section>

        <section className="portfolio-logo-strip" aria-label="Tested across projects">
          <div className="portfolio-container">
            <p>Tested across projects for</p>
            <div className="portfolio-logo-list">
              <div className="portfolio-logo-track">
                {[0, 1, 2].map((groupIndex) => {
                  const isDuplicate = groupIndex > 0
                  return (
                    <div key={groupIndex} className="portfolio-logo-group" aria-hidden={isDuplicate || undefined}>
                      {projectLogos.map((company) => (
                        <a
                          key={`${groupIndex}-${company.name}`}
                          href={company.href}
                          target="_blank"
                          rel="noreferrer"
                          aria-label={isDuplicate ? undefined : `${company.name} website`}
                          tabIndex={isDuplicate ? -1 : undefined}
                          className={`project-logo project-logo-${company.className}`}
                        >
                          <img src={company.src} srcSet={company.srcSet} alt={isDuplicate ? '' : `${company.name} logo`} width={company.width} height={company.height} loading="lazy" decoding="async" />
                        </a>
                      ))}
                    </div>
                  )
                })}
              </div>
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
                trust between design, development, and QA is already eroded across web and mobile releases.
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

        <section className="portfolio-section portfolio-capabilities" id="capabilities">
          <div className="portfolio-container">
            <div className="portfolio-section-heading center">
              <span className="portfolio-kicker">What You Can Compare</span>
              <h2>Figma or image. Website or app.</h2>
              <p>Choose a design reference, then compare the matching implementation.</p>
            </div>
            <div className="portfolio-capability-grid">
              {comparisonWorkflows.map((workflow) => {
                const SourceIcon = workflow.source === 'Figma' ? Figma : workflow.source === 'Image' ? Image : Upload
                const TargetIcon = workflow.target === 'Website' ? Globe2 : workflow.target === 'Mobile App' ? Smartphone : Upload
                return (
                  <article key={`${workflow.source}-${workflow.target}`} className={`capability-card capability-card-${workflow.accent}`}>
                    <div className="capability-flow" aria-hidden="true">
                      <span className="capability-icon"><SourceIcon size={20} aria-hidden="true" /></span>
                      <ArrowRight size={18} className="capability-arrow" aria-hidden="true" />
                      <span className="capability-icon"><TargetIcon size={20} aria-hidden="true" /></span>
                    </div>
                    <h3>{workflow.source} <span>to</span> {workflow.target}</h3>
                    <p>{workflow.description}</p>
                    <div className="capability-badges">
                      {workflow.badges.map((badge) => <span key={badge}>{badge}</span>)}
                    </div>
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
              <h2>From design reference to actionable visual report.</h2>
            </div>

            <div className="step-line" aria-hidden="true" />
            <div className="portfolio-steps-grid">
              {workflowSteps.map((item, index) => (
                <article key={item.title} className="step-card">
                  <span>{index + 1}</span>
                  <h3>{item.title}</h3>
                  <p>{item.description}</p>
                </article>
              ))}
            </div>

            <div className="portfolio-centered-cta">
              <a href="/login" className="portfolio-btn portfolio-btn-primary">
                Try It Now - It&apos;s Free
              </a>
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

        <section className="portfolio-section portfolio-reports" id="reports">
          <div className="portfolio-container portfolio-two-column reverse-on-mobile">
            <article className="portfolio-panel history-panel">
              <input type="text" aria-label="Search history" placeholder="Search by website, app, or project..." />
              <div className="history-list">
                {[
                  { project: 'Homepage Redesign', url: 'Website URL', date: 'Mar 28, 2026', score: 92 },
                  { project: 'Mobile Checkout', url: 'Android App Capture', date: 'Mar 25, 2026', score: 78 },
                  { project: 'Account Screen', url: 'iOS App Upload', date: 'Mar 20, 2026', score: 64 },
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
                attach to an issue, or include in QA sign-off. Website and app runs are saved in Comparison History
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

                  <button type="button" className="plan-cta" onClick={() => handlePlanCta(plan)}>
                    {plan.cta}
                  </button>
                </article>
              ))}
            </div>
          </div>
        </section>

        <section className="portfolio-section portfolio-faq" id="faq">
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
              <a href="/compare" className="portfolio-btn portfolio-btn-inverted">Compare Now</a>
              <a href="#how-it-works">See how it works</a>
            </div>
          </div>
        </section>
      </main>

      <footer className="portfolio-footer" id="contact">
        <div className="portfolio-container">
          <div className="portfolio-footer-grid">
            <div>
              <img src="/assets/branding/pixelperfect-logo.png" alt="Pixel Perfect UI" width="200" height="44" loading="lazy" decoding="async" className="portfolio-footer-logo" />
              <p>Visual comparison for Figma, images, websites and mobile apps.</p>
              <a
                className="portfolio-support-email"
                href="mailto:support.pixelperfectui@gmail.com?subject=Pixel%20Perfect%20UI%20Support"
              >
                support.pixelperfectui@gmail.com
              </a>
            </div>

            <div>
              <h3>Product</h3>
              <a href="#features">Features</a>
              <a href="#pricing">Pricing</a>
              <a href="#capabilities">Supported Inputs</a>
              <a href="#reports">Reports</a>
            </div>

            <div>
              <h3>Resources</h3>
              <a href="#docs">Issue Detection</a>
              <a href="#how-it-works">How It Works</a>
              <a href="#faq">FAQ</a>
              <a href="#reports">History</a>
            </div>

            <div>
              <h3>Company</h3>
              <a href="#top">About</a>
              <a href="#pricing">Pricing</a>
              <a href="/login">Log in</a>
              <a href="mailto:support.pixelperfectui@gmail.com?subject=Pixel%20Perfect%20UI%20Support">Support</a>
            </div>
          </div>

          <div className="portfolio-footer-bottom">&copy; 2026 Pixel Perfect UI. All rights reserved.</div>
        </div>
      </footer>
      {selectedAccessPlan && (
        <div
          className="portfolio-access-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setSelectedAccessPlan(null)
          }}
        >
          <div
            ref={accessDialogRef}
            className="portfolio-access-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="access-dialog-title"
            aria-describedby="access-dialog-description"
            tabIndex={-1}
          >
            <button
              type="button"
              className="portfolio-access-close"
              onClick={() => setSelectedAccessPlan(null)}
              aria-label="Close access inquiry"
            >
              <X size={18} />
            </button>

            <div className="portfolio-access-icon" aria-hidden="true">
              <CreditCard size={22} />
            </div>
            <span className="portfolio-access-kicker">{selectedAccessPlan.name} plan access</span>
            <h2 id="access-dialog-title">Upgrade access is currently handled personally.</h2>
            <p id="access-dialog-description" className="portfolio-access-intro">
              Online payments are not available yet. We are building a secure, streamlined checkout experience and will introduce it soon.
            </p>

            <div className="portfolio-access-note">
              <Clock3 size={18} aria-hidden="true" />
              <p>
                To learn about available payment options, ask a question, or activate your {selectedAccessPlan.name} access, contact our team directly.
              </p>
            </div>

            <a className="portfolio-access-email" href={accessEmailHref}>
              <span className="portfolio-access-email-icon"><Mail size={18} aria-hidden="true" /></span>
              <span>
                <small>Email for payments and access</small>
                <strong>support.pixelperfectui@gmail.com</strong>
              </span>
              <ArrowRight size={18} aria-hidden="true" />
            </a>

            <div className="portfolio-access-actions">
              <a href={accessEmailHref} className="portfolio-btn portfolio-btn-primary">
                <Mail size={16} aria-hidden="true" />
                <span>Email us about {selectedAccessPlan.name}</span>
              </a>
              <button type="button" className="portfolio-access-secondary" onClick={() => setSelectedAccessPlan(null)}>
                Not now
              </button>
            </div>
            <p className="portfolio-access-footnote">Your email app will open with the plan details already included.</p>
          </div>
        </div>
      )}
      {showProfile && (
        <Suspense fallback={null}>
          <ProfilePage onClose={() => setShowProfile(false)} />
        </Suspense>
      )}
    </div>
  )
}

export default PortfolioLandingPage
