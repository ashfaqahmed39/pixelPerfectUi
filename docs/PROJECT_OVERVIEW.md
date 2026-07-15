# Project Overview - Figma-Website UI Comparison Tool

## 🎯 Project Summary

A comprehensive Python + FastAPI tool that compares Figma designs with live websites to detect UI inconsistencies. Features a modern React frontend with real-time updates, multi-layer comparison (structural + visual), and detailed reporting.

## 📦 What's Included

### Complete Project Structure ✅

```
figma-website-diff/
├── backend/                          # Python FastAPI Backend
│   ├── app/
│   │   ├── api/
│   │   │   ├── endpoints.py         # REST API routes
│   │   │   └── websocket.py         # Real-time progress updates
│   │   ├── services/
│   │   │   ├── figma_extractor.py   # Figma API integration
│   │   │   ├── web_analyzer.py      # Playwright website capture
│   │   │   ├── comparator.py        # Multi-layer comparison engine
│   │   │   └── report_generator.py  # JSON/HTML report generation
│   │   ├── utils/
│   │   │   ├── color_utils.py       # Color analysis (Delta E, perceptual)
│   │   │   ├── layout_utils.py      # Layout/spacing comparison
│   │   │   └── image_utils.py       # Image diff (SSIM, perceptual hash)
│   │   ├── models/
│   │   │   └── schemas.py           # Pydantic data models
│   │   ├── config.py                # Configuration management
│   │   └── main.py                  # FastAPI application entry
│   ├── requirements.txt             # Python dependencies
│   ├── Dockerfile                   # Backend container
│   └── .env.example                 # Environment template
│
├── frontend/                         # React + Vite Frontend
│   ├── src/
│   │   ├── components/
│   │   │   ├── Header.tsx           # App header
│   │   │   ├── ComparisonForm.tsx   # Input form with validation
│   │   │   ├── ReportDisplay.tsx    # Results dashboard
│   │   │   └── DiffViewer.tsx       # Interactive difference viewer
│   │   ├── App.tsx                  # Main application
│   │   ├── main.tsx                 # Entry point
│   │   └── index.css                # TailwindCSS styles
│   ├── package.json                 # Node dependencies
│   ├── vite.config.ts               # Vite configuration
│   ├── tailwind.config.js           # TailwindCSS config
│   ├── tsconfig.json                # TypeScript config
│   └── Dockerfile                   # Frontend container
│
│   │   ├── admin/                    # Integrated admin routes under /admin
│   │   │   ├── pages/                # Login, Dashboard, Users, Settings
│   │   │   ├── components/           # Reusable layout/table/modal components
│   │   │   ├── services/             # API layer for auth + admin endpoints
│   │   │   └── context/              # Admin auth state and guards
│
├── local-daemon/                      # Standalone Local Device Helper
│   ├── src/server.js                  # Android/iOS local device API
│   └── scripts/                       # OS background helper installers
│
├── docker-compose.yml               # Multi-container orchestration
├── README.md                        # Main documentation
├── SETUP.md                         # Step-by-step setup guide
└── PROJECT_OVERVIEW.md             # This file
```

## 🛠️ Technology Stack

### Backend
- **Framework**: FastAPI 0.104+ (async Python web framework)
- **Language**: Python 3.11+
- **Web Automation**: Playwright (modern browser automation)
- **Image Processing**: 
  - Pillow (PIL) - Image manipulation
  - OpenCV (headless) - Advanced image processing
  - scikit-image - SSIM calculation
  - imagehash - Perceptual hashing
- **HTTP Client**: httpx, requests
- **HTML Parsing**: BeautifulSoup4
- **CSS Parsing**: cssutils, tinycss2
- **Color Analysis**: extcolors, webcolors
- **Server**: Uvicorn (ASGI server)
- **Validation**: Pydantic 2.5+

### Frontend
- **Framework**: React 18.2+
- **Build Tool**: Vite 5.0+
- **Language**: TypeScript 5.2+
- **Styling**: TailwindCSS 3.3+
- **Icons**: Lucide React
- **HTTP Client**: Axios
- **Notifications**: React Toastify
- **Image Comparison**: React Compare Image
- **Animations**: Framer Motion

### Admin Frontend
- **Framework**: React 18.2+ (integrated under `frontend/src/admin` and served at `/admin`)
- **Build Tool**: Vite 5.0+
- **Language**: TypeScript 5.2+
- **Styling**: TailwindCSS 3.3+
- **Security**: Protected routes, admin-role enforcement, 401/403 session handling

### DevOps
- **Containerization**: Docker
- **Orchestration**: Docker Compose
- **Version Control**: Git

### Local Device Helper
- **Runtime**: Node.js + Express
- **Purpose**: Browser-accessible helper at `http://127.0.0.1:8765` for user-owned Android devices/emulators and macOS iOS simulators
- **Background installers**: macOS LaunchAgent, Linux systemd user service, Windows Scheduled Task

## 🎨 Key Features Implemented

### 1. **Figma Integration**
- ✅ REST API client for Figma
- ✅ File data extraction (design tokens, metadata)
- ✅ Node tree traversal
- ✅ Image export (PNG @ 2x retina)
- ✅ Design token extraction:
  - Colors (RGBA with alpha handling)
  - Typography (font family, size, weight, line-height)
  - Layout properties (padding, spacing, constraints)
  - Effects (shadows, blurs)
  - Bounds and positioning

### 2. **Website Analysis**
- ✅ Playwright browser automation
- ✅ Screenshot capture (full page + element-level)
- ✅ DOM structure extraction with computed styles
- ✅ Color palette extraction
- ✅ Font usage analysis
- ✅ Network interception ready
- ✅ JavaScript rendering support
- ✅ Selector-based component screenshot capture (`screenshot_mode=component` + `component_selector`)
- ✅ Optional login script execution for authenticated pages before capture

### 2.1 **Upload Modes**
- ✅ Figma design image upload mode
- ✅ Website screenshot upload mode
- ✅ Unified upload API endpoint (`/api/v1/upload/image`)

### 2.2 **App Capture Modes**
- ✅ App comparison target in the main comparison form
- ✅ Local Device Helper capture for Android devices/emulators and macOS iOS simulators
- ✅ Android APK and iOS simulator app install/launch/capture flow for Local mode
- ✅ System Android presets and backend/daemon-managed Android emulator sessions
- ✅ App screenshot normalization options for status/navigation bar cropping

### 3. **Comparison Engine**

#### **Structural Comparison**
- ✅ Color matching with Delta E tolerance
- ✅ Font family/size/weight comparison
- ✅ Spacing consistency analysis
- ✅ Layout alignment detection
- ✅ Grid layout analysis
- ✅ Element dimension comparison

#### **Visual Comparison**
- ✅ SSIM (Structural Similarity Index)
- ✅ MSE (Mean Squared Error)
- ✅ Perceptual hashing (pHash, dHash)
- ✅ Pixel-level difference detection
- ✅ Visual diff overlay generation

#### **Difference Classification**
- ✅ Severity levels (Critical, Warning, Info)
- ✅ Difference types:
  - Color mismatches
  - Typography differences
  - Spacing/padding issues
  - Dimension variations
  - Layout problems
  - Missing/extra elements
  - Visual rendering differences

### 4. **Reporting**
- ✅ JSON output (machine-readable)
- ✅ HTML report (human-readable)
- ✅ Plain text summary
- ✅ Visual diff images (side-by-side, overlay, highlight)
- ✅ Match score calculation
- ✅ Categorized difference list
- ✅ CSV export of found issues from frontend report views

### 5. **Admin-Editable System Configuration**
- ✅ DB-backed `system_configs` store
- ✅ Free comparisons for newly registered users is admin-editable
- ✅ Figma request cooldown window in seconds is admin-editable
- ✅ Max issue evidence previews generated per report is admin-editable
- ✅ Existing users are not automatically modified when defaults change

### 5. **API & Real-time Updates**
- ✅ RESTful API endpoints
- ✅ WebSocket for progress updates
- ✅ Background job processing
- ✅ Job status tracking
- ✅ Error handling & validation
- ✅ Interactive API documentation (Swagger/ReDoc)

### 6. **User Interface**
- ✅ Modern, responsive design
- ✅ Form validation
- ✅ Real-time progress bar
- ✅ Side-by-side image comparison slider
- ✅ Interactive difference viewer with expand/collapse
- ✅ Filter by severity/type
- ✅ Toast notifications
- ✅ Loading states & error handling

## 📊 Comparison Workflow

```
User Input (Figma URL + Website URL)
              ↓
    ┌─────────────────────┐
    │  Job Created        │
    │  WebSocket Opened   │
    └──────────┬──────────┘
               ↓
    ┌──────────────────────┐
    │  Parallel Extraction │
    ├──────────┬───────────┤
    │  Figma   │  Website  │
    │  Data    │  Capture  │
    └──────────┴───────────┘
               ↓
    ┌──────────────────────┐
    │  Data Normalization  │
    │  Element Matching    │
    └──────────┬───────────┘
               ↓
    ┌──────────────────────┐
    │  Multi-Layer Compare │
    ├──────────────────────┤
    │  1. Structural Diff  │
    │  2. Style Diff       │
    │  3. Visual Diff      │
    └──────────┬───────────┘
               ↓
    ┌──────────────────────┐
    │  Classification      │
    │  & Scoring           │
    └──────────┬───────────┘
               ↓
    ┌──────────────────────┐
    │  Report Generation   │
    │  JSON + HTML + PNG   │
    └──────────────────────┘
```

## 🚀 Quick Start Commands

### Local Development

```bash
# Backend
cd backend
python -m venv venv
venv\Scripts\activate    # Windows
pip install -r requirements.txt
playwright install chromium
python -m uvicorn app.main:app --reload

# Frontend (new terminal)
cd frontend
npm install
npm run dev
```

### Docker

```bash
docker-compose up --build
```

Access URLs:
- Main frontend: http://localhost:5173
- Admin panel: http://localhost:5173/admin
- Backend API: http://localhost:8000

## 🔧 Configuration Options

### Comparison Tolerances

| Setting | Default | Description |
|---------|---------|-------------|
| `COLOR_TOLERANCE` | 5 | Color difference threshold (Delta E) |
| `SPACING_TOLERANCE` | 2 | Spacing tolerance in pixels |
| `DIMENSION_TOLERANCE` | 2 | Size difference tolerance in pixels |
| `PIXEL_DIFF_THRESHOLD` | 0.95 | SSIM threshold for visual match |

### Viewport Settings

| Setting | Default | Range |
|---------|---------|-------|
| `DEFAULT_VIEWPORT_WIDTH` | 1440 | 320-3840 |
| `DEFAULT_VIEWPORT_HEIGHT` | 1024 | 240-2160 |

## 🎓 Learning Resources & References

### Figma API
- [Official Documentation](https://www.figma.com/developers/api)
- [File Structure](https://www.figma.com/developers/api#get-files-endpoint)
- [Authentication](https://www.figma.com/developers/api#authentication)

### Playwright
- [Python Documentation](https://playwright.dev/python/)
- [Selectors](https://playwright.dev/python/docs/selectors)
- [Screenshots](https://playwright.dev/python/docs/screenshots)

### Image Comparison Algorithms
- [SSIM Paper](https://en.wikipedia.org/wiki/Structural_similarity)
- [Perceptual Hashing](https://www.phash.org/)
- [Color Difference (Delta E)](https://en.wikipedia.org/wiki/Color_difference)

## 🔮 Future Enhancements (Not Implemented)

### Planned Features
- [ ] **Figma Plugin**: Direct export from Figma without API tokens
- [ ] **Element Matching**: Improved pairing of Figma frames to DOM elements
- [ ] **Accessibility Audit**: WCAG compliance checking
- [ ] **Multi-page Support**: Compare entire site maps
- [ ] **Historical Tracking**: Track UI drift over time
- [ ] **CI/CD Integration**: GitHub Actions, GitLab CI pipelines
- [ ] **Slack/Discord Webhooks**: Automated notifications
- [x] **PDF Export**: Professional comparison reports
- [ ] **Annotations**: Allow manual markup of differences
- [ ] **Redis Caching**: Production-ready job queue
- [ ] **Celery Workers**: Distributed task processing
- [x] **Database**: PostgreSQL persistent storage for users, jobs, and comparison history

## 🐛 Known Limitations

1. **Figma API**: Requires access token (free tier available)
2. **Website Access**: Target must be publicly accessible
3. **JavaScript Rendering**: Heavy JS sites may need increased timeout
4. **Element Matching**: Currently basic; no intelligent pairing
5. **Responsive Testing**: Supported through responsive comparison, but each run still depends on available design/capture dimensions
6. **Authentication**: Authenticated website capture requires a user-provided Playwright login script
7. **Dynamic Content**: May miss A/B tests or personalization
8. **Font Loading**: External fonts must load within timeout

## 📝 API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `POST` | `/api/v1/compare` | Start new comparison |
| `GET` | `/api/v1/report/{job_id}` | Get comparison report |
| `GET` | `/api/v1/progress/{job_id}` | Get job progress |
| `GET` | `/api/v1/jobs` | List all jobs |
| `DELETE` | `/api/v1/job/{job_id}` | Delete job |
| `GET` | `/api/v1/health` | Health check |
| `WS` | `/api/v1/ws/progress/{job_id}` | WebSocket progress stream |
| `GET` | `/api/v1/app/local/devices` | List local app devices |
| `POST` | `/api/v1/app/local/install` | Install local app build |
| `POST` | `/api/v1/app/local/capture` | Capture local app screenshot |
| `GET` | `/api/v1/app/system/devices` | List System Android presets |
| `POST` | `/api/v1/app/system/session/start` | Start System Android session |
| `POST` | `/api/v1/app/system/session/capture` | Capture System Android screenshot |

## 🎯 Project Status

**Status**: ✅ **Complete & Ready to Use**

All core features have been implemented:
- ✅ Backend API fully functional
- ✅ Frontend UI complete
- ✅ Multi-layer comparison working
- ✅ Report generation implemented
- ✅ Docker support included
- ✅ Documentation comprehensive

**Next Steps for YOU**:
1. Install dependencies (see SETUP.md)
2. Get Figma API token
3. Run the application
4. Test with sample designs
5. Customize for your use case

## 💡 Use Cases

- **Design QA**: Ensure pixel-perfect implementation
- **Brand Compliance**: Verify brand guidelines are followed
- **A/B Testing**: Compare design variations
- **Regression Testing**: Catch unintended UI changes
- **Handoff Validation**: Check developer implementation accuracy
- **Client Review**: Show design vs implementation differences
- **Documentation**: Generate visual change logs

## 🤝 Contributing

This is a complete, production-ready codebase. Feel free to:
- Fork and extend
- Report bugs
- Suggest features
- Submit pull requests
- Use in commercial projects (check license)

---

**Built with ❤️ for Designers, Developers, and QA Teams**

*Last Updated: 2026*
