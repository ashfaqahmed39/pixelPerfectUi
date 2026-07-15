# Figma-Website UI Comparison Tool

## Overview
This is a full-stack web application that automatically compares Figma designs with live websites to detect visual inconsistencies between design and implementation.

---

## Tech Stack

### Backend (Python/FastAPI)
- **FastAPI** - Modern async Python web framework for REST APIs
- **Playwright** - Browser automation for capturing website screenshots
- **ReportLab** - PDF report generation
- **Pillow (PIL)** - Image processing and comparison
- **PostgreSQL** - Persistent relational database for users, auth, jobs, and history
- **Pydantic** - Data validation and settings management

### Frontend (React/TypeScript)
- **React 18** with TypeScript
- **Vite** - Fast build tool and dev server
- **TailwindCSS** - Utility-first CSS framework
- **Axios** - HTTP client for API calls
- **React-Toastify** - Toast notifications
- **React-Compare-Slider** - Visual side-by-side comparison
- **Lucide React** - Icon library

### Admin Panel Frontend (React/TypeScript)
- Integrated app in `frontend/src/admin`, served under `/admin`
- Dedicated admin login and protected routes
- Dashboard summary cards for account and quota metrics
- User management UI (create, edit, password reset, status, limit updates)
- Settings UI for DB-backed system config (free comparisons, admin bootstrap limit, Figma cooldown, max issue previews)

### Local Device Helper (Node.js)
- Standalone helper in `local-daemon/`
- Runs on the user's computer at `http://127.0.0.1:8765`
- Supports Android devices/emulators on all supported OSes and iOS simulators on macOS
- Provides `/health`, `/diagnostics`, `/devices`, `/install`, `/launch`, and `/screenshot`

---

## Architecture

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   React Frontend │────▶│  FastAPI Backend │────▶│   Figma API     │
│   (Port 5173)    │     │   (Port 8000)    │     │                 │
└─────────────────┘     └─────────────────┘     └─────────────────┘
                               │
                               ▼
                        ┌─────────────────┐
                        │   Playwright    │
                        │ (Website Capture)│
                        └─────────────────┘
```

---

## Key Features & How They Work

### 1. Figma Design Extraction
**Component:** `FigmaExtractor` class → Figma REST API

- Extracts design data using Figma's REST API
- Supports both **Personal Access Tokens** and **OAuth 2.0** authentication
- Uses `/files/{key}/nodes` endpoint for specific frames (faster for large files)
- Caches API responses for 30 minutes to reduce API calls
- Exports design as PNG images for visual comparison

### 2. Website Capture
**Component:** Playwright → Headless Chromium → Screenshot

- Uses Playwright to launch a headless browser
- Captures full-page screenshots at specified viewport sizes
- Extracts computed CSS styles from DOM elements
- Supports custom wait conditions for dynamic content
- Supports optional login script injection (Playwright actions) before capture
- Supports selector-based component-only capture using `component_selector`

### 2.1 Upload-based Comparison Inputs
- Figma side supports uploaded design image input
- Website side supports uploaded screenshot input
- Upload endpoint: `/api/v1/upload/image`

### 2.2 App Screenshot Comparison
- The implementation side can be a website, uploaded website screenshot, app upload, or app capture
- Local mode uses the standalone Local Device Helper for user-owned Android/iOS devices
- System Android mode uses backend `/api/v1/app/system/*` endpoints and an optional System Android daemon
- APK package names are inferred with Android tooling when available; users can still provide package names manually

### 3. Comparison Engine
**Component:** `UIComparator` class → Structural + Visual comparison

- **Structural comparison**: Compares extracted design tokens (colors, typography, spacing)
- **Visual comparison**: Pixel-by-pixel image diff using PIL
- **Hybrid mode**: Combines both approaches
- Calculates **match score** (0-100%) based on differences found

### 4. Difference Detection
Detects these types of differences:
- **Color** - Background, text, border colors
- **Typography** - Font family, size, weight, line-height
- **Spacing** - Margins, padding, gaps
- **Dimensions** - Width, height mismatches
- **Layout** - Position, alignment issues
- **Missing/Extra elements**

### 5. Report Generation
- **HTML Report** - Interactive web-based report
- **PDF Report** - Professional document with:
  - Executive summary with match score
  - Visual comparison screenshots
  - Detailed differences with element names and coordinates
  - Severity levels (Critical, Warning, Info)
- **CSV Export** - Downloadable issues list from report UI

### 6. OAuth 2.0 Integration
**Flow:** Frontend → Backend → Figma OAuth → Token Storage

- Implements Figma OAuth 2.0 flow for higher API rate limits
- Stores tokens securely (file-based, can be upgraded to database)
- Supports token refresh

---

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/compare` | POST | Start a new comparison job (quota enforced for non-admin users) |
| `/api/v1/compare/cooldown-status` | POST | Get real-time cooldown/cache eligibility status for current Figma request |
| `/api/v1/upload/image` | POST | Upload image for Figma/Website upload modes |
| `/api/v1/progress/{job_id}` | GET | Get job progress (polling) |
| `/api/v1/report/{job_id}` | GET | Get comparison results |
| `/api/v1/history` | GET | List past comparisons |
| `/api/v1/oauth/authorize` | GET | Get Figma OAuth URL |
| `/api/v1/oauth/callback` | GET | OAuth callback handler |
| `/api/v1/oauth/status` | GET | Check OAuth status |
| `/api/v1/admin/users` | GET | List users (admin only) |
| `/api/v1/admin/users` | POST | Create user (admin only) |
| `/api/v1/admin/users/{user_id}` | GET | Get user details (admin only) |
| `/api/v1/admin/users/{user_id}` | PUT | Update user details (admin only) |
| `/api/v1/admin/users/{user_id}/password` | PUT | Reset/change user password (admin only) |
| `/api/v1/admin/users/{user_id}/status` | PATCH | Activate/deactivate user (admin only) |
| `/api/v1/admin/users/{user_id}/comparison-limit` | PATCH | Update comparison limit (admin only) |
| `/api/v1/admin/config` | GET | Read admin-editable system config |
| `/api/v1/admin/config` | PUT | Update admin-editable system config |
| `/api/v1/app/local/devices` | GET | List local Android/iOS app devices |
| `/api/v1/app/local/install` | POST | Install local Android APK or iOS simulator app bundle |
| `/api/v1/app/local/launch` | POST | Launch local app |
| `/api/v1/app/local/capture` | POST | Capture local app screenshot |
| `/api/v1/app/system/devices` | GET | List System Android device presets/status |
| `/api/v1/app/system/images` | GET | List System Android image installation statuses |
| `/api/v1/app/system/session/start` | POST | Start System Android emulator session |
| `/api/v1/app/system/session/install` | POST | Install APK in System Android session |
| `/api/v1/app/system/session/launch` | POST | Launch APK in System Android session |
| `/api/v1/app/system/session/capture` | POST | Capture System Android screenshot |

`/api/v1/admin/config` includes settings like:
- `free_comparisons_for_new_user`
- `admin_comparison_limit`
- `figma_request_cooldown_seconds`
- `max_issue_previews`

---

## Data Flow

1. **User submits** a Figma design input and an implementation input (website URL, uploaded screenshot, app upload, Local capture, or System Android capture)
2. **Backend creates job** and returns job ID
3. **Frontend polls** `/progress/{job_id}` for updates
4. **Backend extracts** Figma design data via API
5. **Backend captures** website screenshot via Playwright or stores an uploaded/captured app screenshot
6. **Comparison engine** analyzes both and finds differences
7. **Reports generated** (HTML + PDF)
8. **Results returned** to frontend with match score and differences

---

## Project Structure

```
figma-website-diff/
├── backend/
│   ├── app/
│   │   ├── api/comparison_endpoints.py # Comparison REST API routes
│   │   ├── api/app_endpoints.py     # App capture routes
│   │   ├── api/admin_endpoints.py   # Admin routes
│   │   ├── config.py                # App configuration
│   │   ├── models/schemas.py        # Pydantic models
│   │   └── services/
│   │       ├── figma_extractor.py   # Figma API integration
│   │       ├── figma_oauth.py       # OAuth 2.0 handling
│   │       ├── website_analyzer.py  # Playwright capture
│   │       ├── ui_comparator.py     # Comparison logic
│   │       └── pdf_generator.py     # PDF reports
│   ├── data/                        # Development token/cache files
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   │   ├── ComparisonForm.tsx   # Input form
│   │   │   ├── ReportDisplay.tsx    # Results view
│   │   │   ├── FigmaOAuth.tsx       # OAuth UI
│   │   │   └── DiffViewer.tsx       # Diff visualization
│   │   └── App.tsx
│   ├── package.json
│   └── vite.config.ts
│
├── local-daemon/
│   ├── src/server.js                # Local Device Helper API
│   └── scripts/                     # OS background helper installers
```

---

## Key Technical Decisions

1. **Async job processing** - Long comparisons run in background, frontend polls for progress
2. **Caching** - Figma API responses cached to avoid rate limits
3. **Node ID support** - Fetch specific frames instead of entire files for large designs
4. **Hybrid comparison** - Combines structural and visual analysis for accuracy
5. **OAuth 2.0** - Higher rate limits (vs 2 req/min for personal tokens)

---

## Running the Project

### Backend
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

### Admin Panel
```bash
# Served by frontend dev server
open http://localhost:5173/admin
```

---

## Environment Variables

### Backend (.env)
```
FIGMA_CLIENT_ID=your_client_id
FIGMA_CLIENT_SECRET=your_client_secret
FIGMA_REDIRECT_URI=http://localhost:8000/api/v1/oauth/callback

# Figma uncached/force-refresh cooldown seed default (seconds)
FIGMA_REQUEST_COOLDOWN_SECONDS=120
```

These backend env values are used as first-run defaults for DB-backed runtime settings.
Admins can modify runtime values from Admin Panel -> Settings without editing env files.

---

*Generated for Figma-Website UI Comparison Tool*
