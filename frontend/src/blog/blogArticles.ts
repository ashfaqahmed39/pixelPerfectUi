import type { BlogArticle } from './blogTypes'

const dates = { publishedAt: '2026-08-13', modifiedAt: '2026-08-26' }
const illustrativeDisclosure = 'These figures demonstrate how a team could track the workflow; they are not measured client results.'

export const blogArticles: BlogArticle[] = [
  {
    slug: 'pixel-perfect-ui-testing-guide',
    title: 'Pixel Perfect UI Testing: A Practical Guide for Product and QA Teams',
    description: 'Learn how product, design, development, and QA teams use pixel perfect UI testing to find visual defects and approve releases with confidence.',
    summary: 'A complete framework for turning design references into repeatable, measurable UI checks.',
    category: 'UI Testing', keywords: ['pixel perfect UI', 'UI testing', 'QA testing'], ...dates, readingMinutes: 9, featured: true,
    relatedSlugs: ['visual-qa-workflow-figma-to-production', 'qa-testing-reports-accuracy-heatmaps-defects', 'visual-qa-for-product-managers'],
    sections: [
      { id: 'meaning', title: 'What pixel perfect UI testing means', paragraphs: ['Pixel perfect UI testing compares an implemented interface with an approved visual reference. The goal is not perfection for its own sake. It is to make spacing, typography, color, alignment, assets, and responsive behavior observable before users encounter a defect.', 'A useful process combines human judgment with visual comparison. A score or heatmap identifies where to look; the team decides whether each difference is intentional, acceptable, or a release blocker.'] },
      { id: 'workflow', title: 'A repeatable testing workflow', bullets: ['Choose the approved Figma frame or reference image.', 'Capture the website or mobile app at the matching viewport.', 'Align dimensions and compare in split, overlay, and pixel-difference views.', 'Classify differences by severity and assign clear owners.', 'Re-run the comparison after fixes and retain the report for approval.'] },
      { id: 'roles', title: 'How each role contributes', paragraphs: ['Designers define the intended result, developers resolve implementation drift, QA teams validate repeatability, and product managers decide release impact. Shared visual evidence removes ambiguity from handoffs and keeps feedback tied to a specific region of the interface.'] },
      { id: 'measurement', title: 'Measure improvement without misleading precision', paragraphs: ['Track consistent indicators such as unresolved mismatch regions, severity, review time, and repeat comparisons. Treat accuracy scores as decision support rather than a substitute for accessibility, usability, or functional testing.'], callout: { title: 'Illustrative example', text: `A team could record a change from 18 review comments to 6 and reduce a visual approval cycle from 90 minutes to 35 minutes. ${illustrativeDisclosure}`, illustrative: true } },
      { id: 'configuration', title: 'Record the comparison configuration', paragraphs: ['A result is only reproducible when the team records the reference version, implementation source, viewport width and height, device or browser conditions, crop, tolerance, content state, and excluded dynamic regions. Keep these details with the defect or release record.'], bullets: ['Reference file and frame identifier', 'Implementation URL, build, or screenshot', 'Viewport, device, zoom, and orientation', 'Theme, account, locale, and test data', 'Known dynamic regions and accepted differences'] },
    ],
  },
  {
    slug: 'ui-testing-vs-visual-testing-vs-visual-regression',
    title: 'UI Testing vs Visual Testing vs Visual Regression Testing',
    description: 'Understand the differences between UI testing, visual testing, and visual regression testing, including when each method belongs in QA.',
    summary: 'Choose the right test for behavior, appearance, and unintended change.',
    category: 'Testing Strategy', keywords: ['UI testing', 'visual testing', 'visual regression testing'], ...dates, readingMinutes: 7,
    relatedSlugs: ['pixel-perfect-ui-testing-guide', 'web-ui-testing-checklist', 'mobile-app-ui-testing-guide'],
    sections: [
      { id: 'ui-testing', title: 'UI testing validates behavior', paragraphs: ['UI testing checks whether people can complete an interaction: submit a form, navigate a menu, recover from an error, or finish checkout. Automated UI tests usually assert elements, states, and outcomes rather than visual fidelity.'] },
      { id: 'visual-testing', title: 'Visual testing validates appearance', paragraphs: ['Visual testing compares what was rendered with a design or approved reference. It catches clipped text, incorrect fonts, spacing drift, missing assets, color changes, and responsive layout problems that behavioral assertions often miss.'] },
      { id: 'regression', title: 'Visual regression protects an established baseline', paragraphs: ['Visual regression testing compares a new build with a previously accepted build. It is especially valuable after shared CSS changes, component-library updates, dependency upgrades, and responsive refactors. A design comparison asks whether implementation matches intent; regression testing asks whether an accepted interface changed unexpectedly.'] },
      { id: 'combine', title: 'Use the methods together', bullets: ['Use functional UI tests for critical journeys.', 'Use design comparison before accepting new or redesigned interfaces.', 'Use visual regression checks to protect stable screens.', 'Keep accessibility tests separate because visual similarity does not prove accessibility.'] },
      { id: 'decision-table', title: 'Choose the test from the question you need answered', paragraphs: ['If the question is “Can a customer complete checkout?”, use functional UI testing. If it is “Does this build match the approved design?”, use design comparison. If it is “Did an accepted screen change unexpectedly?”, use visual regression. If it is “Can everyone operate the interface?”, use accessibility testing.'], bullets: ['Behavior changed: functional or end-to-end test', 'New interface fidelity: Figma or image comparison', 'Unexpected visible change: accepted-baseline comparison', 'Keyboard or assistive technology: accessibility test', 'Loading or interaction delay: performance test'] },
    ],
  },
  {
    slug: 'web-ui-testing-checklist',
    title: 'Web UI Testing Checklist Before Release',
    description: 'Use this practical web UI testing checklist to review responsive layouts, typography, states, accessibility, and visual consistency before release.',
    summary: 'A release-ready checklist for responsive websites and web applications.',
    category: 'Web QA', keywords: ['web UI testing', 'QA testing checklist', 'website visual testing'], ...dates, readingMinutes: 8,
    relatedSlugs: ['visual-qa-workflow-figma-to-production', 'ui-testing-vs-visual-testing-vs-visual-regression', 'website-revamp-visual-qa-xsolla-80-level'],
    sections: [
      { id: 'references', title: 'Prepare stable references', bullets: ['Confirm the correct design version and content.', 'Match viewport width, height, zoom, and device-pixel ratio.', 'Use deterministic data where dates, ads, or user content may change.', 'Record intentional implementation differences before review.'] },
      { id: 'visual', title: 'Review the visible interface', bullets: ['Typography: family, weight, size, line height, wrapping, and truncation.', 'Layout: grid, alignment, spacing, container width, and overflow.', 'Color and effects: fills, borders, shadows, gradients, and opacity.', 'Assets: image crop, icon size, resolution, and loading fallback.', 'States: hover, focus, active, disabled, empty, loading, and error.'] },
      { id: 'responsive', title: 'Test responsive transitions', paragraphs: ['Do not check only common device presets. Test just before and after breakpoints, with long labels, enlarged text, and narrow content areas. Visual comparison at matching widths makes layout jumps and accidental overflow easier to isolate.'] },
      { id: 'release', title: 'Define a release decision', bullets: ['Block defects that hide content, prevent interaction, or break brand-critical layouts.', 'Schedule minor cosmetic differences with an owner and rationale.', 'Attach comparison evidence to the release ticket.', 'Re-test changed regions and one neighboring viewport.'] },
      { id: 'evidence', title: 'Capture evidence another person can reproduce', paragraphs: ['For each defect, include the page, component, visible state, viewport, approved reference, implementation capture, expected result, actual result, severity, and the comparison view that best explains the mismatch. Do not rely on a cropped image without its dimensions and context.'] },
    ],
  },
  {
    slug: 'mobile-app-ui-testing-guide',
    title: 'Mobile App UI Testing Across Screen Sizes and Devices',
    description: 'Build a mobile app UI testing strategy for varied screen sizes, densities, safe areas, themes, keyboards, and platform behavior.',
    summary: 'Find visual problems that appear only on real mobile configurations.',
    category: 'Mobile QA', keywords: ['mobile app UI testing', 'mobile visual testing', 'app QA'], ...dates, readingMinutes: 8,
    relatedSlugs: ['mobile-app-visual-qa-last-man-stands', 'pixel-perfect-ui-testing-guide', 'qa-testing-reports-accuracy-heatmaps-defects'],
    sections: [
      { id: 'matrix', title: 'Build a useful device matrix', paragraphs: ['Start with product analytics and supported platform versions. Cover a compact phone, a common mid-size device, a large phone, and any supported tablet class. Include both operating systems when the product ships on both, because text rendering and controls differ.'] },
      { id: 'conditions', title: 'Control comparison conditions', bullets: ['Match design dimensions and display density.', 'Account for safe areas, status bars, and navigation regions.', 'Stabilize time, network content, animations, and test data.', 'Capture light and dark themes where supported.', 'Test the software keyboard, rotation, and enlarged text.'] },
      { id: 'defects', title: 'Prioritize mobile-specific defects', paragraphs: ['Clipped actions, content under system bars, tiny touch targets, keyboard overlap, and unreadable contrast deserve more weight than a small decorative offset. Review complete tasks as well as isolated screens so visual fixes do not damage interaction.'] },
      { id: 'cadence', title: 'Create a sustainable cadence', bullets: ['Compare redesigned screens against Figma during development.', 'Run a focused smoke set on every release candidate.', 'Run the broader device matrix before major releases.', 'Retain accepted references for later regression checks.'] },
      { id: 'keyboard-safe-area', title: 'Test the states static designs often miss', paragraphs: ['Open the software keyboard on forms, rotate where supported, increase system text size, test long localized labels, and inspect loading, empty, error, offline, permission, and interrupted states. Compare only after the state is stable, but include these conditions in the overall mobile UI test strategy.'] },
    ],
  },
  {
    slug: 'visual-qa-workflow-figma-to-production',
    title: 'Visual QA Workflow: From Figma to Production',
    description: 'Follow a practical visual QA workflow from approved Figma frames through development, staging review, defect resolution, and production sign-off.',
    summary: 'Turn design handoff into an evidence-based production approval process.',
    category: 'Visual QA', keywords: ['visual QA', 'Figma to website', 'visual testing workflow'], ...dates, readingMinutes: 8,
    relatedSlugs: ['pixel-perfect-ui-testing-guide', 'web-ui-testing-checklist', 'visual-qa-for-product-managers'],
    sections: [
      { id: 'baseline', title: 'Freeze the intended baseline', paragraphs: ['Agree which Figma frame, component state, content, and viewport represent acceptance. If implementation must differ for accessibility or technical reasons, document the decision before comparison so reviewers do not repeatedly report it.'] },
      { id: 'development', title: 'Compare during development', paragraphs: ['Early comparisons find structural drift while CSS and component decisions are still inexpensive to change. Start with layout and typography, then inspect assets, borders, shadows, and detailed spacing after the page geometry is stable.'] },
      { id: 'triage', title: 'Triage with shared evidence', bullets: ['Attach the reference, actual capture, viewport, and comparison view.', 'Describe the affected component rather than saying the page looks wrong.', 'Separate systemic defects from one-off content issues.', 'Assign severity according to user and release impact.'] },
      { id: 'production', title: 'Close the loop in production', paragraphs: ['After deployment, run a focused comparison against the approved reference to catch environment-specific fonts, asset paths, feature flags, and responsive behavior. Keep the final report with the release record.'] },
      { id: 'handoff-record', title: 'Create a compact visual acceptance record', paragraphs: ['Store the Figma frame or exported reference, implementation URL or build, target dimensions, known deviations, comparison report, unresolved accepted issues, and final approver together. This record prevents later regression checks from treating undocumented drift as an approved baseline.'] },
    ],
  },
  {
    slug: 'visual-qa-for-product-managers',
    title: 'How Product Managers Use Visual QA for Better Acceptance Reviews',
    description: 'Learn how product managers can use visual QA evidence to clarify acceptance criteria, prioritize UI defects, and reduce subjective release debates.',
    summary: 'Make UI acceptance clearer without turning product managers into pixel inspectors.',
    category: 'Product Management', keywords: ['product manager QA', 'visual QA', 'acceptance review'], ...dates, readingMinutes: 7,
    relatedSlugs: ['pixel-perfect-ui-testing-guide', 'visual-qa-workflow-figma-to-production', 'qa-testing-reports-accuracy-heatmaps-defects'],
    sections: [
      { id: 'criteria', title: 'Make visual intent part of acceptance', paragraphs: ['A product manager does not need to prescribe every CSS value. Acceptance criteria should identify the approved reference, required responsive states, critical content hierarchy, accessibility expectations, and known deviations.'] },
      { id: 'prioritize', title: 'Prioritize by product impact', bullets: ['Release blocker: content or action is inaccessible.', 'Major: hierarchy, layout, or brand presentation is materially wrong.', 'Minor: visible drift that does not damage the task.', 'Accepted difference: intentional and documented.'] },
      { id: 'conversation', title: 'Replace opinion with a shared artifact', paragraphs: ['Overlay and difference views give design, engineering, and QA a common starting point. The product manager can focus the decision on user impact and release scope instead of mediating subjective descriptions.'] },
      { id: 'metrics', title: 'Track the process, not vanity scores', paragraphs: ['Useful indicators include time from first review to approval, repeated defects, unresolved major regions, and acceptance reopenings.'], callout: { title: 'Illustrative example', text: `A product team could target fewer than two reopened visual defects per release and a same-day acceptance decision for standard pages. ${illustrativeDisclosure}`, illustrative: true } },
    ],
  },
  {
    slug: 'qa-testing-reports-accuracy-heatmaps-defects',
    title: 'QA Testing Reports: Accuracy Scores, Heatmaps, and Actionable Defects',
    description: 'Learn how to interpret visual QA accuracy scores and heatmaps, then turn comparison evidence into defects developers can resolve quickly.',
    summary: 'Convert visual comparison output into precise, actionable QA reports.',
    category: 'QA Reporting', keywords: ['QA testing reports', 'accuracy score', 'visual diff heatmap'], ...dates, readingMinutes: 7,
    relatedSlugs: ['pixel-perfect-ui-testing-guide', 'web-ui-testing-checklist', 'visual-qa-for-product-managers'],
    sections: [
      { id: 'scores', title: 'Read accuracy scores in context', paragraphs: ['An overall score summarizes image similarity but cannot determine whether a difference matters. A tiny changed region may contain a critical missing action, while a large dynamic image may lower similarity without harming the experience.'] },
      { id: 'heatmaps', title: 'Use heatmaps to locate patterns', paragraphs: ['Concentrated edges around many elements often indicate a font or scaling mismatch. Repeated horizontal bands may reveal line-height or container spacing drift. A single solid region can point to missing content, an incorrect asset, or an unexpected state.'] },
      { id: 'defect', title: 'Write an actionable visual defect', bullets: ['Name the page, component, state, and viewport.', 'Link the approved reference and actual capture.', 'Describe expected and actual behavior precisely.', 'Attach the most useful split, overlay, or heatmap view.', 'State severity and user impact.', 'Record dynamic content or rendering conditions.'] },
      { id: 'limits', title: 'Know what a visual report cannot prove', paragraphs: ['A visual match does not verify keyboard use, screen-reader semantics, business rules, security, performance, or complete interaction behavior. Keep visual QA inside a broader quality strategy.'] },
    ],
  },
  {
    slug: 'vivasoft-visual-testing-workflow',
    title: 'Vivasoft Workflow Story: Visual Testing Across Product Delivery',
    description: 'See how a consistent visual testing workflow can support Vivasoft product delivery across design, development, QA, and release review.',
    summary: 'A factual workflow story about applying visual checks across Vivasoft products.',
    category: 'Workflow Story', keywords: ['Vivasoft QA', 'visual testing workflow', 'product QA'], ...dates, readingMinutes: 6,
    relatedSlugs: ['pixel-perfect-ui-testing-guide', 'visual-qa-workflow-figma-to-production', 'qa-testing-reports-accuracy-heatmaps-defects'],
    sections: [
      { id: 'context', title: 'A shared workflow across products', paragraphs: ['Vivasoft products go through this visual testing workflow. Using a consistent comparison process gives teams a common way to review implemented interfaces against approved designs while preserving the separate functional and accessibility checks each product needs.'] },
      { id: 'handoff', title: 'Connect design handoff to QA', paragraphs: ['The reference, viewport, actual capture, and difference evidence travel together. That structure helps a distributed delivery team avoid vague feedback and gives developers enough context to reproduce each mismatch.'] },
      { id: 'repeat', title: 'Make the process repeatable', bullets: ['Define references during design handoff.', 'Compare high-risk screens during implementation.', 'Triage visible differences before release acceptance.', 'Re-run changed screens after correction.', 'Retain reports with delivery evidence.'] },
      { id: 'illustration', title: 'How teams can measure adoption', callout: { title: 'Illustrative example', text: `A delivery group could track the percentage of redesigned screens compared before release, average visual review time, and repeated mismatch categories. ${illustrativeDisclosure}`, illustrative: true } },
    ],
  },
  {
    slug: 'website-revamp-visual-qa-xsolla-80-level',
    title: 'Website Revamp Visual QA: Xsolla Portfolio and 80 Level Examples',
    description: 'Explore a visual QA approach for website revamps, informed by its use on the Xsolla portfolio website and 80 Level website revamp.',
    summary: 'Use stable references and focused comparison to control visual drift during redesigns.',
    category: 'Workflow Story', keywords: ['website revamp QA', 'Xsolla portfolio', '80 Level website'], ...dates, readingMinutes: 7,
    relatedSlugs: ['web-ui-testing-checklist', 'visual-qa-workflow-figma-to-production', 'ui-testing-vs-visual-testing-vs-visual-regression'],
    sections: [
      { id: 'context', title: 'Revamps create concentrated visual risk', paragraphs: ['The Xsolla portfolio website revamp and the 80 Level website revamp used this visual testing workflow. Website redesigns change many connected layers at once: layout, typography, assets, templates, responsive rules, and content behavior.'] },
      { id: 'baseline', title: 'Compare against redesign intent', paragraphs: ['A legacy screenshot is useful for regression context, but the approved redesign should be the acceptance reference. Match content and viewport wherever possible, then isolate global differences such as font loading or container width before reporting individual components.'] },
      { id: 'templates', title: 'Review templates and edge cases', bullets: ['Test representative landing, listing, detail, and editorial templates.', 'Include long titles, missing images, and variable card counts.', 'Check breakpoints around navigation and multi-column transitions.', 'Verify production fonts, image transforms, and caching behavior.'] },
      { id: 'illustration', title: 'A practical revamp dashboard', callout: { title: 'Illustrative example', text: `A revamp team could report 24 representative pages checked across four viewport widths, with all blocker-level visual differences resolved before launch. ${illustrativeDisclosure}`, illustrative: true } },
    ],
  },
  {
    slug: 'mobile-app-visual-qa-last-man-stands',
    title: 'Mobile App Visual QA: Last Man Stands Workflow Example',
    description: 'Learn how visual QA can support mobile app delivery through the workflow used for the Last Man Stands app.',
    summary: 'Apply design comparison to mobile screens, device conditions, and release evidence.',
    category: 'Workflow Story', keywords: ['Last Man Stands app', 'mobile app visual QA', 'mobile UI testing'], ...dates, readingMinutes: 6,
    relatedSlugs: ['mobile-app-ui-testing-guide', 'qa-testing-reports-accuracy-heatmaps-defects', 'pixel-perfect-ui-testing-guide'],
    sections: [
      { id: 'context', title: 'Visual QA for a mobile product', paragraphs: ['The Last Man Stands app used this visual testing workflow. Mobile review needs more than a single screenshot because system UI, safe areas, density, text rendering, and screen proportions affect the final result.'] },
      { id: 'capture', title: 'Capture comparable app states', bullets: ['Use stable test accounts and representative data.', 'Match platform, theme, screen dimensions, and system bars.', 'Wait for fonts, images, and transitions to settle.', 'Record device and operating-system details with the result.'] },
      { id: 'triage', title: 'Triage for mobile impact', paragraphs: ['Prioritize obscured controls, unsafe-area overlap, keyboard collisions, clipping, and content hierarchy before decorative differences. Follow visual checks with interaction and accessibility testing on supported devices.'] },
      { id: 'illustration', title: 'An example release measure', callout: { title: 'Illustrative example', text: `A mobile team could compare 12 priority screens on compact and large devices, then record zero unresolved blocker-level visual defects at sign-off. ${illustrativeDisclosure}`, illustrative: true } },
    ],
  },
]

export const blogArticleBySlug = new Map(blogArticles.map((article) => [article.slug, article]))

export function getBlogArticle(slug: string) {
  return blogArticleBySlug.get(slug)
}

export function getBlogPath(article: BlogArticle) {
  return `/blog/${article.slug}`
}

export function getRelatedArticles(article: BlogArticle) {
  return article.relatedSlugs.flatMap((slug) => {
    const related = getBlogArticle(slug)
    return related ? [related] : []
  })
}

export function getArticleWordCount(article: BlogArticle) {
  const text = [
    article.title,
    article.description,
    article.summary,
    ...article.sections.flatMap((section) => [
      section.title,
      ...(section.paragraphs || []),
      ...(section.bullets || []),
      section.callout?.title || '',
      section.callout?.text || '',
    ]),
  ].join(' ')
  return text.trim().split(/\s+/).filter(Boolean).length
}

export function getReadingMinutes(article: BlogArticle) {
  return Math.max(1, Math.ceil(getArticleWordCount(article) / 200))
}

export function getArticleProductPath(article: BlogArticle) {
  if (article.slug === 'pixel-perfect-ui-testing-guide') return '/pixel-perfect-ui-testing'
  if (article.slug === 'ui-testing-vs-visual-testing-vs-visual-regression') return '/visual-regression-testing'
  if (article.category === 'Web QA') return '/figma-to-website-comparison'
  if (article.category === 'Mobile QA') return '/figma-to-mobile-app-comparison'
  if (article.category === 'QA Reporting') return '/ui-testing-tool'
  return '/use-cases'
}
