import { useState } from 'react'
import { Link } from 'react-router-dom'
import './portfolio.css'

const whyCards = [
  {
    title: 'Detect Spacing, Colors, and Fonts',
    text: 'Automatically identify layout drift, incorrect colors, and font mismatches before release.',
  },
  {
    title: 'Visual Regression Prevention',
    text: 'Protect your UI across builds by detecting unintended visual changes early.',
  },
  {
    title: 'Pixel-Perfect Accuracy',
    text: 'Inspect every detail down to a single pixel using overlays and diff views.',
  },
  {
    title: 'Automated Figma to Website Comparison',
    text: 'Upload your Figma and website and instantly compare implementation accuracy.',
  },
]

const featureCards = [
  {
    index: '1',
    title: 'Pixel Diff Engine',
    text: 'See every pixel that breaks perfection instantly.',
  },
  {
    index: '2',
    title: 'Drag-to-Compare Overlay',
    text: 'Slide between design intent and final implementation effortlessly.',
  },
  {
    index: '3',
    title: 'Spacing & Alignment Checker',
    text: 'Catch layout issues before QA ever sees them.',
  },
  {
    index: '4',
    title: 'Typography & Color Detection',
    text: 'Protect your brand consistency from font weight to color.',
  },
]

const roles = [
  {
    title: 'For Designers',
    text: 'Identify spacing, typography, and layout mismatches early.',
  },
  {
    title: 'For Developers',
    text: 'Compare builds against designs to debug faster and reduce rework.',
  },
  {
    title: 'For QA Engineers',
    text: 'Detect regressions and visual bugs early across environments.',
  },
  {
    title: 'For Product Teams',
    text: 'Align design, engineering, and QA while maintaining UI quality.',
  },
]

const processSteps = [
  {
    title: 'Upload your Figma design',
    text: 'Select a frame and capture exact layout, spacing, and typography.',
  },
  {
    title: 'Enter website URL or screenshot',
    text: 'Provide live or staging URL and capture responsive screenshots.',
  },
  {
    title: 'Get your mismatch report',
    text: 'Review pixel diffs, spacing errors, and share reports with your team.',
  },
]

const plans = [
  {
    name: 'Free',
    price: '$0',
    subtitle: 'Perfect for trying out',
    features: ['5 comparisons/month', 'Basic features', 'Community support'],
    featured: false,
  },
  {
    name: 'Pro',
    price: '$20',
    subtitle: 'For most businesses',
    features: ['Everything in Free', 'Unlimited comparisons', 'Priority support'],
    featured: true,
  },
  {
    name: 'Team',
    price: '$99',
    subtitle: 'Perfect for teams',
    features: ['Everything in Pro', 'Team collaboration', 'Analytics dashboard'],
    featured: false,
  },
]

const blogs = [
  {
    type: 'Blogs',
    title: 'How to Improve Your Design Workflow with Visual Comparison Tools',
  },
  {
    type: 'News',
    title: 'How to Improve Your Design Workflow with Visual Comparison Tools',
  },
  {
    type: 'News',
    title: 'How to Improve Your Design Workflow with Visual Comparison Tools',
  },
]

const faqItems = [
  {
    question: 'How Accurate is the Pixel Comparison?',
    answer:
      'Pixel Perfect UI performs pixel-level analysis between your Figma frame and website capture to highlight spacing, alignment, and color differences.',
  },
  {
    question: 'Does it work with responsive designs?',
    answer:
      'Yes. You can compare different viewport sizes and validate each responsive breakpoint separately.',
  },
  {
    question: 'How does the Figma integration work?',
    answer:
      'Paste your Figma link, select a frame, and start visual comparison directly with your implementation.',
  },
  {
    question: 'What browsers are supported?',
    answer: 'Modern Chromium-based browsers are supported for consistent comparison behavior.',
  },
]

function PortfolioLandingPage() {
  const [isVideoOpen, setIsVideoOpen] = useState(false)
  const [isVideoLoading, setIsVideoLoading] = useState(false)
  const [videoEmbedError, setVideoEmbedError] = useState(false)
  const [compareSlider, setCompareSlider] = useState(50)
  const [openFaq, setOpenFaq] = useState(0)

  const youtubeUrl = 'https://www.youtube.com/watch?v=gJctVD_oMx4'
  const youtubeEmbedUrl = 'https://www.youtube.com/embed/gJctVD_oMx4?autoplay=1&rel=0&modestbranding=1'

  const handleVideoPlay = () => {
    setVideoEmbedError(false)
    setIsVideoLoading(true)
    setIsVideoOpen(true)
  }

  const handleVideoLoaded = () => {
    setIsVideoLoading(false)
  }

  const handleVideoError = () => {
    setIsVideoLoading(false)
    setIsVideoOpen(false)
    setVideoEmbedError(true)
  }

  return (
    <div className="ppui-page">
      <header className="ppui-top-nav">
        <img src="/assets/hero/pixelperfect-ui.svg" alt="Pixelperfect" className="ppui-logo" />
        <nav>
          <a href="#features">Features</a>
          <a href="#pricing">Pricing</a>
          <a href="#resources">Resources</a>
          <a href="#blog">Blog</a>
          <a href="#contact">Contact</a>
        </nav>
        <Link to="/login" className="ppui-login">
          Login
        </Link>
      </header>

      <main className="ppui-main">
        <section className="ppui-hero">
          <div className="ppui-hero-title-wrap">
            <img src="/assets/hero/star-1.png" alt="" aria-hidden="true" className="hero-star" />
            <img src="/assets/hero/cursor-45.png" alt="" aria-hidden="true" className="hero-cursor" />
            <h1>
              <span className="line line-1">
                Your Website
              </span>
              <span className="line line-2">
                Should Match
                <img src="/assets/hero/hero-sticker.png" alt="" aria-hidden="true" className="hero-sticker" />
                <span className="word-your">Your</span>
              </span>
              <span className="line line-3">
                <span className="figma-word">Figma.</span>
                <span className="pixel-phrase">
                  <span className="pixel-word">Now It Does</span>
                </span>
              </span>
            </h1>
          </div>
          <p className="hero-sub-copy">
            Automatically compare your Figma design with your live website. Find pixel mismatches,
            spacing errors, alignment issues instantly.
          </p>
          <div className="ppui-hero-actions">
            <Link to="/login" className="ppui-btn ppui-btn-primary">
              Start Free
              <span aria-hidden="true">›</span>
            </Link>
            <Link to="/home" className="ppui-btn ppui-btn-secondary">
              Watch Demo
            </Link>
          </div>

          <div className="ppui-trust-row">
            <img src="/assets/hero/trust-avatars.png" alt="" aria-hidden="true" className="avatars" />
            <div className="trust-copy">
              <span className="stars" aria-hidden="true">
                ★★★★★
              </span>
              <p>Trusted by designers, developers &amp; QA teams at top companies</p>
            </div>
          </div>
        </section>

        <section className="ppui-section ppui-mismatch">
          <div className="ppui-video-card">
            {!isVideoOpen && (
              <button type="button" className="ppui-video-poster" onClick={handleVideoPlay} aria-label="Play product video">
                <img
                  src="/assets/hero/video-card-fallback.png"
                  alt="Pixelperfect UI product demo thumbnail"
                />
                <span className="ppui-video-play" aria-hidden="true">
                  <img src="/assets/hero/video-play-icon.png" alt="" />
                </span>
              </button>
            )}

            {isVideoOpen && (
              <div className="ppui-video-frame-wrap">
                <iframe
                  src={youtubeEmbedUrl}
                  title="Pixelperfect UI demo video"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                  allowFullScreen
                  loading="eager"
                  onLoad={handleVideoLoaded}
                  onError={handleVideoError}
                />
                {isVideoLoading && (
                  <div className="ppui-video-loader" role="status" aria-live="polite">
                    <span className="spinner" aria-hidden="true" />
                    <span>Loading video...</span>
                  </div>
                )}
              </div>
            )}
          </div>
          {videoEmbedError && (
            <p className="ppui-video-error">
              Unable to load the embedded video.
              {' '}
              <a href={youtubeUrl} target="_blank" rel="noopener noreferrer">
                Watch on YouTube
              </a>
              .
            </p>
          )}
        </section>

        <section className="ppui-section ppui-compare-showcase">
          <div className="ppui-mismatch-background" aria-hidden="true">
          <div className="ppui-pixel-top" aria-hidden="true">
            <img src="/assets/mismatch/pixel-top.png" alt="" />
          </div>

          <div className="ppui-compare-shell">
            <h2>
              <span className="title-main">Spot Every </span>
              <span className="title-pixel">Mismatch Instantly</span>
            </h2>
            <p>Drag the slider to see the magic happen</p>

            <div className="ppui-compare-canvas">
              <div className="compare-layer compare-figma">
                <img src="/assets/mismatch/website-design.png" alt="Figma design reference" />
              </div>

              <div className="compare-layer compare-web" style={{ clipPath: `inset(0 0 0 ${compareSlider}%)` }}>
                <img src="/assets/mismatch/figma-design.png" alt="Website implementation design" />
              </div>

              <span className="compare-tag figma">Figma Design</span>
              <span className="compare-tag web">Website Design</span>

              <div className="compare-divider" style={{ left: `${compareSlider}%` }}>
                <img src="/assets/mismatch/slider-handle.png" alt="" aria-hidden="true" />
              </div>

              <input
                type="range"
                min={0}
                max={100}
                value={compareSlider}
                onChange={(event) => setCompareSlider(Number(event.target.value))}
                aria-label="Drag to compare figma and website design"
              />
            </div>
            </div>
          </div>

          <div className="ppui-pixel-bottom" aria-hidden="true">
            <img src="/assets/mismatch/pixel-bottom.png" alt="" />
          </div>
        </section>

        <section className="ppui-section ppui-block" id="features">
          <h2>What Makes Us Different</h2>
          <div className="ppui-grid two">
            {whyCards.map((card, index) => (
              <article key={card.title} className={`ppui-card why-${index + 1}`}>
                <h3>{card.title}</h3>
                <p>{card.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section ppui-lavender">
          <h2>From Idea to Done</h2>
          <div className="ppui-grid four">
            {featureCards.map((card) => (
              <article key={card.index} className="ppui-card feature-card">
                <span className="pill">{card.index}</span>
                <h3>{card.title}</h3>
                <p>{card.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section">
          <h2>Built for Every Role</h2>
          <div className="ppui-grid four slim">
            {roles.map((role) => (
              <article key={role.title} className="ppui-card role-card">
                <div className="role-icon" aria-hidden="true" />
                <h3>{role.title}</h3>
                <p>{role.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section ppui-lavender">
          <h2>Built on TRUST</h2>
          <article className="ppui-testimonial">
            <p className="badge">5/5</p>
            <h3>5x faster testing!</h3>
            <p>
              Testing has become faster and more reliable with clear visual reviews and structured
              feedback loops.
            </p>
          </article>
        </section>

        <section className="ppui-section">
          <h2>How it Works</h2>
          <div className="ppui-grid three">
            {processSteps.map((step, index) => (
              <article key={step.title} className="ppui-card step-card">
                <span className="step-number">{index + 1}</span>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section ppui-lavender" id="pricing">
          <h2>Choose Your Perfect Plan</h2>
          <div className="ppui-grid three">
            {plans.map((plan) => (
              <article key={plan.name} className={`ppui-card plan-card ${plan.featured ? 'featured' : ''}`}>
                <h3>{plan.name}</h3>
                <p className="price">{plan.price}</p>
                <p className="per">/month</p>
                <p className="plan-subtitle">{plan.subtitle}</p>
                <ul>
                  {plan.features.map((feature) => (
                    <li key={feature}>{feature}</li>
                  ))}
                </ul>
                <button type="button">Choose plan</button>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section" id="blog">
          <h2>Catch Up on the Latest News</h2>
          <div className="ppui-grid three">
            {blogs.map((blog, index) => (
              <article key={`${blog.type}-${index}`} className="ppui-card blog-card">
                <div className="blog-thumb" aria-hidden="true" />
                <span>{blog.type}</span>
                <h3>{blog.title}</h3>
              </article>
            ))}
          </div>
        </section>

        <section className="ppui-section ppui-faq" id="resources">
          <h2>Frequently Asked Questions</h2>
          <div className="faq-list">
            {faqItems.map((item, index) => {
              const isOpen = index === openFaq
              return (
                <article key={item.question} className={`faq-item ${isOpen ? 'open' : ''}`}>
                  <button type="button" onClick={() => setOpenFaq(isOpen ? -1 : index)}>
                    <span>{item.question}</span>
                    <span>{isOpen ? '-' : '+'}</span>
                  </button>
                  {isOpen && <p>{item.answer}</p>}
                </article>
              )
            })}
          </div>
        </section>

        <section className="ppui-bottom-cta" id="contact">
          <h2>Stop Guessing. Start Shipping Pixel-Perfect UI</h2>
          <div className="ppui-hero-actions">
            <Link to="/login" className="ppui-btn ppui-btn-primary">
              Start Free
            </Link>
            <Link to="/home" className="ppui-btn ppui-btn-secondary">
              Watch Demo
            </Link>
          </div>
        </section>
      </main>
    </div>
  )
}

export default PortfolioLandingPage
