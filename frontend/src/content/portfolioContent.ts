export const comparisonWorkflows = [
  { source: 'Figma', target: 'Website', description: 'Compare a Figma frame with a live page or website screenshot.', badges: ['Figma link', 'URL or upload'], accent: 'violet' },
  { source: 'Figma', target: 'Mobile App', description: 'Validate an Android or iOS screen against its Figma design.', badges: ['Figma link', 'Capture or upload'], accent: 'cyan' },
  { source: 'Image', target: 'Website', description: 'Use an uploaded design image as the reference for a web page.', badges: ['PNG, JPG, SVG', 'URL or upload'], accent: 'pink' },
  { source: 'Image', target: 'Mobile App', description: 'Compare an app capture or screenshot with an uploaded design.', badges: ['PNG, JPG, SVG', 'Capture or upload'], accent: 'amber' },
  { source: 'Figma Upload', target: 'Website Upload', description: 'Compare an exported Figma design with an uploaded website screenshot.', badges: ['Design upload', 'Website upload'], accent: 'blue' },
  { source: 'Figma Upload', target: 'Mobile Upload', description: 'Compare an exported Figma design with an uploaded mobile screenshot.', badges: ['Design upload', 'App upload'], accent: 'green' },
]

export const workflowSteps = [
  { title: 'Choose your reference', description: 'Paste a Figma link or upload a PNG, JPG, JPEG, or SVG design image.' },
  { title: 'Select website or app', description: 'Choose the implementation type so the comparison uses the right capture and sizing controls.' },
  { title: 'Capture or upload', description: 'Enter a website URL, capture a connected mobile app, or upload an implementation screenshot.' },
  { title: 'Configure the comparison', description: 'Set the viewport, device and crop needed for an accurate visual check.' },
  { title: 'Review the report', description: 'Inspect the score, visual diff views, severity-tagged issues, history, and downloadable reports.' },
]

export const faqItems = [
  { question: 'What can I compare with Pixel Perfect UI?', answer: 'You can compare a Figma frame or uploaded design image against a website URL, uploaded website screenshot, live mobile app capture, or uploaded app screenshot.' },
  { question: 'What image formats are supported?', answer: 'Design and implementation uploads support PNG, JPG, JPEG, and SVG files. A raster screenshot is best when you need a direct pixel-by-pixel comparison.' },
  { question: 'How does the Figma integration work?', answer: 'Connect with Figma OAuth or provide a Personal Access Token. Pixel Perfect UI extracts the file and frame identifiers from the Figma URL and fetches the selected design for comparison.' },
  { question: 'Can I compare a mobile app with a Figma design?', answer: 'Yes. Use a connected Android or iOS device to capture the running app, or upload an app screenshot, then compare it with a Figma frame or uploaded reference image.' },
  { question: 'Can I compare private or staging websites?', answer: 'Yes. Public URLs work directly, while supported login configuration can prepare authenticated website sessions before capture. You can also upload a screenshot when direct capture is not suitable.' },
  { question: 'How accurate is the visual comparison?', answer: 'The accuracy score reflects matched pixels across the compared images. Configurable tolerance, viewport, crop, and device controls help reduce false differences caused by sizing, system bars, anti-aliasing, or font rendering.' },
]
