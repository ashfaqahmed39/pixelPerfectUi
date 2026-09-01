export interface MarketingSection {
  title: string
  paragraphs?: string[]
  bullets?: string[]
}

export interface MarketingFaq {
  question: string
  answer: string
}

export interface MarketingPageContent {
  path: string
  title: string
  description: string
  eyebrow: string
  heading: string
  lead: string
  primaryKeyword: string
  benefits: string[]
  sections: MarketingSection[]
  audiences: { name: string; outcome: string }[]
  faqs: MarketingFaq[]
  relatedPaths: string[]
  modifiedAt: string
}

const modifiedAt = '2026-08-26'

export const marketingPages: MarketingPageContent[] = [
  {
    path: '/figma-to-website-comparison',
    title: 'Compare Figma Designs with Websites | Pixel Perfect UI',
    description: 'Compare a Figma frame with a live website or screenshot. Inspect overlays, pixel differences, accuracy scores, and actionable UI reports.',
    eyebrow: 'Figma to website comparison',
    heading: 'Compare your Figma design with the website you built.',
    lead: 'Capture the implementation at a controlled viewport, align it with the approved Figma frame, and replace subjective review comments with visible comparison evidence.',
    primaryKeyword: 'compare Figma design with website',
    benefits: ['Figma link or exported design', 'Live URL or uploaded screenshot', 'Split, overlay, side-by-side, and pixel-difference views', 'Accuracy score, issue details, and downloadable report'],
    sections: [
      { title: 'Start with the approved design state', paragraphs: ['Choose the exact Figma frame, component state, content, and viewport that define acceptance. Pixel Perfect UI can read a shared Figma URL through OAuth or a personal access token, and it also accepts exported PNG, JPG, JPEG, or SVG references.', 'A stable reference prevents teams from comparing against an outdated draft. Record intentional implementation changes before review so accessibility or technical decisions are not repeatedly reported as defects.'] },
      { title: 'Capture the implementation under matching conditions', paragraphs: ['Enter a public website URL, configure a supported authenticated session, or upload a website screenshot. Match viewport dimensions, content, zoom, and crop before interpreting differences.'], bullets: ['Wait for web fonts and images to load.', 'Use stable test data for dates, ads, and personalized content.', 'Compare important responsive states separately.', 'Use component capture when a full page contains unavoidable dynamic regions.'] },
      { title: 'Inspect the difference instead of guessing', paragraphs: ['Use split view to inspect corresponding regions, overlay to spot alignment drift, side-by-side view for overall hierarchy, and pixel difference views to locate concentrated mismatch areas. The accuracy score is a navigation aid, not an automatic release decision.', 'Review typography, spacing, container widths, assets, borders, shadows, wrapping, and responsive transitions. Then classify each meaningful difference by impact and owner.'] },
      { title: 'Turn review evidence into an actionable report', paragraphs: ['Keep the reference, implementation capture, viewport, comparison views, and issue details together. Developers receive reproducible evidence, designers can verify intent, and QA can rerun the same comparison after a fix.'] },
    ],
    audiences: [
      { name: 'Frontend developers', outcome: 'Find CSS and layout drift while changes are still inexpensive.' },
      { name: 'QA teams', outcome: 'Create repeatable acceptance evidence for each viewport.' },
      { name: 'Designers', outcome: 'Review implementation fidelity against the approved frame.' },
      { name: 'Agencies', outcome: 'Make client review specific and reproducible.' },
    ],
    faqs: [
      { question: 'Can I compare a Figma design with a live website?', answer: 'Yes. Select a Figma frame, enter the website URL, choose the matching viewport, and generate visual comparison views and a report.' },
      { question: 'Can I compare a private or staging website?', answer: 'Supported authenticated sessions can prepare a private page before capture. You can also upload a screenshot when direct capture is not suitable.' },
      { question: 'Does a high accuracy score prove the website is correct?', answer: 'No. The score summarizes pixel similarity. Teams still need to assess user impact, accessibility, interaction, dynamic content, and intentional differences.' },
    ],
    relatedPaths: ['/pixel-perfect-ui-testing', '/website-screenshot-comparison', '/ui-testing-tool'],
    modifiedAt,
  },
  {
    path: '/figma-to-mobile-app-comparison',
    title: 'Compare Figma with Mobile Apps | Pixel Perfect UI',
    description: 'Compare Figma designs with Android and iOS app screenshots. Control system bars, device dimensions, crops, and visual difference reports.',
    eyebrow: 'Figma to mobile app comparison',
    heading: 'Validate mobile app screens against their Figma designs.',
    lead: 'Compare an approved mobile frame with a connected-device capture or uploaded screenshot while accounting for screen size, density, safe areas, and system UI.',
    primaryKeyword: 'compare Figma design with mobile app',
    benefits: ['Android and iOS workflows', 'Connected capture or screenshot upload', 'Status-bar and bottom-bar controls', 'Visual diff views and review reports'],
    sections: [
      { title: 'Choose a comparable device state', paragraphs: ['Use the approved Figma frame for the same platform, theme, content, and interaction state as the implementation. A compact phone and a large phone should be treated as separate acceptance conditions rather than scaled versions of one reference.'] },
      { title: 'Control mobile rendering variables', bullets: ['Match screen dimensions and orientation.', 'Account for status bars, navigation bars, safe areas, and cutouts.', 'Wait for transitions, images, and fonts to settle.', 'Use deterministic accounts and content.', 'Record platform and operating-system details with the result.'], paragraphs: ['Pixel Perfect UI provides controls for cropping or excluding system regions so those pixels do not hide meaningful interface differences.'] },
      { title: 'Prioritize defects by mobile impact', paragraphs: ['Start with clipped actions, content under system bars, keyboard collisions, unsafe-area overlap, unreadable hierarchy, and missing assets. Decorative offsets matter, but they should not outrank defects that prevent someone from completing a task.'] },
      { title: 'Retain evidence for release review', paragraphs: ['Attach the design reference, app capture, device configuration, and useful comparison view to the release record. Repeat the comparison after corrections and keep accepted captures available for later baseline checks.'] },
    ],
    audiences: [
      { name: 'Mobile QA', outcome: 'Repeat visual checks across controlled device conditions.' },
      { name: 'App developers', outcome: 'Locate safe-area, density, and responsive drift.' },
      { name: 'Product designers', outcome: 'Validate shipped screens against platform-specific intent.' },
      { name: 'Release managers', outcome: 'Keep visual approval evidence with the release.' },
    ],
    faqs: [
      { question: 'Can I compare both Android and iOS screens?', answer: 'Yes. Capture or upload the platform-specific screen and compare it with the corresponding Figma frame or exported design.' },
      { question: 'How are mobile system bars handled?', answer: 'Configuration options help crop or exclude top and bottom system regions so the design and app capture can be aligned accurately.' },
      { question: 'Does visual comparison replace mobile functional testing?', answer: 'No. Continue testing interaction, accessibility, performance, permissions, networking, and platform behavior separately.' },
    ],
    relatedPaths: ['/pixel-perfect-ui-testing', '/visual-regression-testing', '/use-cases'],
    modifiedAt,
  },
  {
    path: '/pixel-perfect-ui-testing',
    title: 'Pixel Perfect UI Testing Tool for Web and Apps',
    description: 'Run pixel perfect UI testing with Figma or image references, website and mobile captures, visual diffs, accuracy scores, and QA reports.',
    eyebrow: 'Pixel perfect UI testing',
    heading: 'Make pixel-perfect review measurable and repeatable.',
    lead: 'Pixel Perfect UI brings the approved reference, implementation capture, visual differences, issue context, and report into one workflow for web and mobile teams.',
    primaryKeyword: 'pixel perfect UI testing tool',
    benefits: ['Web and mobile comparison', 'Figma and image references', 'Configurable viewport and tolerance', 'Shared visual QA evidence'],
    sections: [
      { title: 'Pixel perfect does not mean blind perfection', paragraphs: ['Pixel-perfect testing makes visible differences observable. Teams still decide whether each difference is a defect, an acceptable rendering variation, or an intentional product decision.', 'Use comparison evidence to protect hierarchy, readability, responsive behavior, interaction states, and brand-critical presentation. Avoid blocking releases over harmless antialiasing while ignoring clipped content or missing actions.'] },
      { title: 'Use one repeatable review sequence', bullets: ['Confirm the approved reference and content.', 'Capture the implementation at matching dimensions.', 'Align crop, system UI, and dynamic regions.', 'Inspect split, overlay, and difference views.', 'Classify meaningful issues by impact.', 'Rerun after fixes and retain the report.'] },
      { title: 'Cover the visible defect classes functional tests miss', paragraphs: ['Behavioral UI tests can confirm that a button submits a form, but they may not detect a clipped label, incorrect font, broken grid, hidden focus ring, low-contrast state, or image crop. Visual checks complement functional and accessibility testing rather than replacing them.'] },
      { title: 'Give every role the same evidence', paragraphs: ['Designers define intended presentation, developers fix implementation drift, QA controls repeatability, and product owners decide release impact. Shared captures and diff views reduce translation loss between those responsibilities.'] },
    ],
    audiences: [
      { name: 'QA teams', outcome: 'Standardize visual acceptance without relying on memory.' },
      { name: 'Developers', outcome: 'Resolve mismatches with exact visual context.' },
      { name: 'Design and product', outcome: 'Approve intentional results with fewer subjective debates.' },
      { name: 'Agencies', outcome: 'Document delivery quality for client review.' },
    ],
    faqs: [
      { question: 'What is pixel perfect UI testing?', answer: 'It compares an implemented interface with an approved visual reference to reveal differences in layout, typography, color, spacing, assets, and responsive presentation.' },
      { question: 'What can Pixel Perfect UI compare?', answer: 'It supports Figma frames or uploaded design images against website URLs, website screenshots, mobile app captures, and uploaded app screenshots.' },
      { question: 'Is pixel-perfect testing the same as accessibility testing?', answer: 'No. Visual similarity does not prove keyboard access, semantic structure, screen-reader support, contrast compliance, or usability.' },
    ],
    relatedPaths: ['/figma-to-website-comparison', '/figma-to-mobile-app-comparison', '/ui-testing-tool'],
    modifiedAt,
  },
  {
    path: '/visual-regression-testing',
    title: 'Visual Regression Testing with Baseline Comparison',
    description: 'Compare current web or mobile captures with approved image baselines to identify unintended visual changes using overlays, diffs, and reports.',
    eyebrow: 'Visual regression baseline comparison',
    heading: 'Catch unintended UI changes against an approved baseline.',
    lead: 'Use an accepted screenshot as the reference, capture the current implementation under matching conditions, and inspect what changed before release.',
    primaryKeyword: 'visual regression testing tool',
    benefits: ['Approved image baselines', 'Repeat web and mobile captures', 'Configurable visual comparison', 'Evidence for regression triage'],
    sections: [
      { title: 'Define the right baseline', paragraphs: ['A regression baseline should represent an accepted interface state, not simply the previous build. Record viewport, device, content, theme, and any excluded dynamic regions so the next run remains comparable.'] },
      { title: 'Stabilize before comparing', bullets: ['Use deterministic test data.', 'Disable or wait for animation.', 'Keep viewport and device-pixel conditions consistent.', 'Control dates, ads, random content, and personalization.', 'Verify fonts and assets have finished loading.'] },
      { title: 'Separate noise from release risk', paragraphs: ['Antialiasing, system rendering, and dynamic content can create harmless differences. Configure tolerance carefully, then prioritize missing content, shifted layouts, broken responsive states, incorrect assets, and changes to important actions.', 'Pixel Perfect UI supports repeatable baseline comparison and review reports. It does not currently claim an automated CI/CD approval pipeline.'] },
      { title: 'Combine regression and design comparison', paragraphs: ['Use design comparison to decide whether a new interface matches intent. After approval, retain the accepted result as a baseline for later regression checks. The two workflows answer different questions and work best together.'] },
    ],
    audiences: [
      { name: 'QA engineers', outcome: 'Investigate unintended visible changes with reproducible evidence.' },
      { name: 'Frontend teams', outcome: 'Check shared CSS and component updates before release.' },
      { name: 'Product teams', outcome: 'Distinguish approved change from accidental drift.' },
      { name: 'Mobile teams', outcome: 'Repeat baseline checks under known device conditions.' },
    ],
    faqs: [
      { question: 'What is a visual regression baseline?', answer: 'It is an accepted screenshot or image used as the reference for checking whether a later implementation changed unexpectedly.' },
      { question: 'Does Pixel Perfect UI integrate with CI/CD?', answer: 'Pixel Perfect UI currently supports baseline comparison and repeat review workflows, but this page does not claim an automated CI/CD approval integration.' },
      { question: 'How do I reduce false differences?', answer: 'Keep content, viewport, fonts, assets, animation, device conditions, crop, and tolerance consistent between the baseline and current capture.' },
    ],
    relatedPaths: ['/website-screenshot-comparison', '/pixel-perfect-ui-testing', '/ui-testing-tool'],
    modifiedAt,
  },
  {
    path: '/website-screenshot-comparison',
    title: 'Website Screenshot Comparison Tool | Pixel Perfect UI',
    description: 'Compare website screenshots or a live URL with a reference image using split, overlay, side-by-side, pixel difference, and QA report views.',
    eyebrow: 'Website screenshot comparison',
    heading: 'Compare website screenshots with visual evidence you can act on.',
    lead: 'Upload reference and implementation screenshots, or capture a live URL, then inspect layout and rendering differences in focused comparison views.',
    primaryKeyword: 'website screenshot comparison tool',
    benefits: ['PNG, JPG, JPEG, and SVG references', 'Live URL or screenshot input', 'Viewport and crop controls', 'Multiple visual difference modes'],
    sections: [
      { title: 'Choose the comparison that matches your question', paragraphs: ['Compare a design export with an implementation screenshot to validate delivery, or compare an accepted screenshot with a later capture to investigate regression. Use images with matching dimensions and content whenever possible.'] },
      { title: 'Prepare screenshots for accurate alignment', bullets: ['Capture at the same viewport and zoom.', 'Use the same page state and test data.', 'Wait for fonts, images, and lazy content.', 'Crop browser or system chrome consistently.', 'Record intentionally dynamic regions.'] },
      { title: 'Use the right view for each defect', paragraphs: ['Side-by-side view supports overall review. Split view helps scan corresponding regions. Overlay exposes alignment drift. Pixel-difference views make concentrated changes easier to locate. Switch views instead of expecting one visualization to answer every question.'] },
      { title: 'Share a reproducible finding', paragraphs: ['A useful visual defect includes the page or screen, state, dimensions, reference, actual capture, expected outcome, severity, and the comparison view that best explains the issue.'] },
    ],
    audiences: [
      { name: 'Manual QA', outcome: 'Compare pages without writing visual automation.' },
      { name: 'Developers', outcome: 'Inspect implementation drift from a supplied reference.' },
      { name: 'Designers', outcome: 'Review exported designs against delivered screens.' },
      { name: 'Product owners', outcome: 'Make release decisions from concrete visual evidence.' },
    ],
    faqs: [
      { question: 'Can I compare two uploaded screenshots?', answer: 'Yes. Upload the design or baseline image and the implementation screenshot, then configure alignment and generate comparison views.' },
      { question: 'Can the tool capture a live website?', answer: 'Yes. Enter a website URL and viewport. Screenshot upload remains available when direct capture is not appropriate.' },
      { question: 'Which image formats are supported?', answer: 'Reference and implementation uploads support PNG, JPG, JPEG, and SVG. Raster screenshots are usually best for direct pixel comparison.' },
    ],
    relatedPaths: ['/figma-to-website-comparison', '/visual-regression-testing', '/pixel-perfect-ui-testing'],
    modifiedAt,
  },
  {
    path: '/ui-testing-tool',
    title: 'Visual UI Testing Tool for Web and Mobile QA',
    description: 'Test visible web and mobile UI quality against Figma, image, or accepted screenshot references with visual diffs and actionable reports.',
    eyebrow: 'Visual UI testing tool',
    heading: 'Add visual evidence to your UI testing workflow.',
    lead: 'Use functional tests to verify behavior and Pixel Perfect UI to inspect visible implementation quality across websites and mobile apps.',
    primaryKeyword: 'UI testing tool for web and mobile applications',
    benefits: ['Web and mobile workflows', 'Design and baseline references', 'Visible defect investigation', 'Reports for cross-functional review'],
    sections: [
      { title: 'Understand what visual UI testing covers', paragraphs: ['Visual UI testing examines rendered presentation: typography, layout, responsive behavior, assets, color, effects, clipping, overflow, and visible states. Functional automation answers whether an interaction works; visual comparison answers whether the result looks as intended.'] },
      { title: 'Use complementary quality checks', bullets: ['Functional tests for critical user journeys.', 'Accessibility tests for semantics and assistive technology.', 'Visual design comparison for new interfaces.', 'Visual regression checks for accepted interfaces.', 'Performance tests for loading and interaction responsiveness.'] },
      { title: 'Create a practical release set', paragraphs: ['Start with high-traffic, high-risk, and brand-critical screens. Include representative responsive widths and mobile device classes. Expand only when the team can maintain stable references and act on the resulting differences.'] },
      { title: 'Report issues developers can reproduce', paragraphs: ['Include the reference, implementation source, dimensions, state, comparison evidence, severity, and user impact. Avoid vague reports such as “not pixel perfect” when a specific component, property, and condition can be identified.'] },
    ],
    audiences: [
      { name: 'QA teams', outcome: 'Add visible quality checks to release acceptance.' },
      { name: 'Web developers', outcome: 'Find responsive and styling regressions.' },
      { name: 'Mobile developers', outcome: 'Check screens under controlled device conditions.' },
      { name: 'Product teams', outcome: 'Review visual impact alongside functional readiness.' },
    ],
    faqs: [
      { question: 'Is Pixel Perfect UI a functional testing tool?', answer: 'Its primary purpose is visual comparison and reporting. Keep functional automation for interactions, business rules, and end-to-end journeys.' },
      { question: 'Can it test web and mobile interfaces?', answer: 'Yes. It supports website URLs or screenshots and mobile app captures or uploaded app screenshots.' },
      { question: 'Who should review visual results?', answer: 'QA controls repeatability, developers investigate implementation, designers verify intent, and product owners assess release impact.' },
    ],
    relatedPaths: ['/pixel-perfect-ui-testing', '/visual-regression-testing', '/use-cases'],
    modifiedAt,
  },
  {
    path: '/use-cases',
    title: 'Visual QA Use Cases for Product Delivery Teams',
    description: 'See how QA teams, frontend developers, designers, product managers, mobile teams, and agencies use visual comparison evidence.',
    eyebrow: 'Use cases by role',
    heading: 'One visual reference. Clear evidence for every delivery role.',
    lead: 'Pixel Perfect UI gives each role the comparison context needed to make a different decision without creating separate versions of the truth.',
    primaryKeyword: 'visual QA use cases',
    benefits: ['QA release acceptance', 'Developer implementation review', 'Design and product approval', 'Agency delivery evidence'],
    sections: [
      { title: 'QA teams: make visual checks repeatable', paragraphs: ['Define references, dimensions, states, and severity rules. Attach comparison evidence to defects and rerun changed regions before closing them. Keep accessibility and functional checks as independent quality gates.'] },
      { title: 'Developers: find drift before handoff', paragraphs: ['Compare during implementation, starting with geometry and typography before polishing effects. A focused overlay or split view can expose the shared CSS decision behind many individual mismatches.'] },
      { title: 'Design and product: approve intent and impact', paragraphs: ['Designers verify whether implementation reflects the approved reference. Product managers decide whether a difference affects hierarchy, usability, brand, or release scope. Document intentional deviations once.'] },
      { title: 'Agencies and distributed teams: reduce translation loss', paragraphs: ['Give reviewers the reference, actual capture, viewport, difference evidence, and report together. This shortens feedback loops and prevents vague instructions from moving between client, design, engineering, and QA.'] },
    ],
    audiences: [
      { name: 'QA teams', outcome: 'Repeatable visual acceptance and defect evidence.' },
      { name: 'Frontend developers', outcome: 'Earlier detection of implementation drift.' },
      { name: 'Design and product', outcome: 'Intent-based acceptance decisions.' },
      { name: 'Software agencies', outcome: 'Clearer client review and delivery records.' },
    ],
    faqs: [
      { question: 'Does every role need to use the tool directly?', answer: 'No. One person can configure and run the comparison while the resulting visual evidence and report support cross-functional review.' },
      { question: 'When should teams start visual QA?', answer: 'Begin during implementation, not only before release. Structural differences are cheaper to correct before the interface is considered finished.' },
      { question: 'How should teams prioritize visual defects?', answer: 'Prioritize blocked content and actions first, then material hierarchy, responsive, brand, and readability issues before minor decorative drift.' },
    ],
    relatedPaths: ['/ui-testing-tool', '/figma-to-website-comparison', '/figma-to-mobile-app-comparison'],
    modifiedAt,
  },
]

const marketingPageByPath = new Map(marketingPages.map((page) => [page.path, page]))

export function getMarketingPage(pathname: string) {
  const normalizedPath = pathname.replace(/\/+$/, '') || '/'
  return marketingPageByPath.get(normalizedPath)
}
