# Pixel Perfect UI - Setup Guide

## Prerequisites
- Docker and Docker Compose installed
- Git installed
- Stable internet connection for initial build

## Quick Start

### 1. Clone the Repository
```bash
git clone <repository-url>
cd pixel-perfect-ui
```

### 2. Configure Environment Variables
Create a `.env` file from the provided template:
```bash
cp env .env
```

The `.env` file includes:
- **Database Configuration**: PostgreSQL credentials
- **SMTP Configuration**: Email service settings
- **Figma OAuth**: Client ID and secret for Figma integration
- **Application Settings**: Debug mode, CORS origins, API prefix
- **AWS S3** (Optional): For production profile image storage

### 3. Build Docker Images
```bash
# Using the build script (recommended)
./build-docker.sh

# Or manually
docker-compose build
```

### 4. Start the Services
```bash
docker-compose up
```

Or run in detached mode:
```bash
docker-compose up -d
```

### 5. Access the Applications
- **Frontend**: http://localhost:5173
- **Admin Panel**: http://localhost:5173/admin
- **Backend API**: http://localhost:8000
- **API Documentation**: http://localhost:8000/api/docs
- **PostgreSQL**: localhost:5432

## Services

### Frontend (React + Vite)
- Port: 5173
- Hot reload enabled for development
- Built with React, TypeScript, TailwindCSS

### Admin Panel (React + Vite)
- Served by the main frontend at `/admin`
- Source lives in `frontend/src/admin`
- Admin login, dashboard, users, and settings pages
- Uses backend admin APIs (`/api/v1/admin/*`)
- Includes Settings page for DB-backed system config:
  - free comparisons for new users
  - admin comparison limit (bootstrap default admin quota)
  - Figma request cooldown window in seconds
  - max issue evidence image previews per report

### Backend (FastAPI)
- Port: 8000
- Auto-reload enabled for development
- Includes Playwright for website capture
- Image processing with OpenCV and scikit-image
- Supports `/api/v1/upload/image` for comparison upload modes
- Supports login script injection and selector-based screenshot options

### Main Comparison Frontend Feature Highlights
- Figma input supports URL+token and uploaded design image
- Website input supports URL capture and uploaded screenshot
- Optional login script injection before screenshot capture
- Component selector capture mode for component-level screenshots
- App comparison target for Android/iOS app screenshots
- Local Device Helper support for user-owned Android devices/emulators and macOS iOS simulators
- System Android support for backend/daemon-managed Android emulator sessions
- CSV download of found issues from report pages

### Database (PostgreSQL)
- Port: 5432
- Data persisted in Docker volume `postgres-data`
- Automatic health checks

## Common Commands

### View Logs
```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f backend
docker-compose logs -f frontend
docker-compose logs -f db
```

### Stop Services
```bash
docker-compose down
```

### Rebuild After Changes
```bash
# Rebuild specific service
docker-compose build backend

# Rebuild all services
docker-compose build --no-cache
```

### Database Management
```bash
# Access PostgreSQL shell
docker exec -it pixel-perfect-db psql -U postgres -d pixel_perfect_ui

# Backup database
docker exec pixel-perfect-db pg_dump -U postgres pixel_perfect_ui > backup.sql

# Restore database
docker exec -i pixel-perfect-db psql -U postgres pixel_perfect_ui < backup.sql
```

### Clean Up
```bash
# Stop and remove containers, networks
docker-compose down

# Also remove volumes (WARNING: deletes database data)
docker-compose down -v

# Remove all unused Docker resources
docker system prune -a
```

## Troubleshooting

### Build Timeout Issues
If you encounter timeout errors during build:
1. Check your internet connection
2. The Dockerfile includes extended timeout settings (1000s)
3. Large packages are installed separately to avoid timeouts
4. See `DOCKER_BUILD_FIX.md` for detailed troubleshooting

### Environment Variable Warnings
If you see warnings about unset variables:
```
WARN[0000] The "POSTGRES_USER" variable is not set.
```
Make sure you have created the `.env` file from the template.

### Database Connection Issues
If the backend can't connect to the database:
1. Wait for the database to be healthy (check with `docker-compose ps`)
2. Verify database credentials in `.env` match docker-compose.yml
3. Check logs: `docker-compose logs db`

### Port Already in Use
If ports 5173, 8000, or 5432 are already in use:
1. Stop the conflicting service
2. Or modify the port mappings in `docker-compose.yml`

### Playwright Browser Issues
If Playwright fails to launch browsers:
- The Dockerfile includes all necessary dependencies
- Chromium is installed during the build process
- Check backend logs for specific errors

## Development Workflow

### Making Code Changes

#### Backend Changes
1. Edit files in `./backend`
2. Changes are auto-reloaded (uvicorn --reload)
3. No rebuild needed for Python code changes
4. Rebuild only if you modify `requirements.txt` or `Dockerfile`

#### Frontend Changes
1. Edit files in `./frontend`
2. Vite hot-reload will update automatically
3. No rebuild needed for code changes
4. Rebuild only if you modify `package.json` or `Dockerfile`

#### Admin Panel Changes
1. Edit files in `./frontend/src/admin`
2. Vite hot-reload will update automatically
3. No rebuild needed for code changes
4. Rebuild only if you modify `frontend/package.json` or `frontend/Dockerfile`

### Running Tests
```bash
# Backend tests
docker-compose exec backend pytest

# Frontend tests
docker-compose exec frontend npm test
```

### Database Migrations
```bash
# Create a new migration
docker-compose exec backend alembic revision --autogenerate -m "description"

# Apply migrations
docker-compose exec backend alembic upgrade head

# Rollback migration
docker-compose exec backend alembic downgrade -1
```

## Production Deployment

For production deployment:
1. Update `.env` with production values
2. Set `ENVIRONMENT=production`
3. Configure AWS S3 for profile image storage
4. Use production Dockerfiles if available
5. Set up proper SSL/TLS certificates
6. Configure a reverse proxy (nginx/traefik)
7. Set up monitoring and logging

## Environment Variables Reference

Backend app runtime variables (including `ADMIN_COMPARISON_LIMIT`) should be managed in `backend/.env`.
Root `.env` is primarily for docker-compose orchestration variables.

### Required Variables
- `POSTGRES_USER`: Database username
- `POSTGRES_PASSWORD`: Database password
- `POSTGRES_DB`: Database name
- `DEBUG`: Enable debug mode (True/False)
- `API_V1_PREFIX`: API route prefix
- `CORS_ORIGINS`: Allowed CORS origins (JSON array)
- `FRONTEND_URL`: Frontend application URL

### Optional Variables
- `SMTP_HOST`: SMTP server for emails
- `SMTP_PORT`: SMTP port
- `SMTP_USER`: SMTP username
- `SMTP_PASSWORD`: SMTP password
- `SENDER_EMAIL`: From email address
- `SENDER_NAME`: From name
- `FIGMA_CLIENT_ID`: Figma OAuth client ID
- `FIGMA_CLIENT_SECRET`: Figma OAuth client secret
- `FIGMA_REDIRECT_URI`: OAuth callback URL
- `GOOGLE_CLIENT_ID`: Google OAuth client ID
- `GOOGLE_CLIENT_SECRET`: Google OAuth client secret
- `GOOGLE_REDIRECT_URI`: Google OAuth frontend redirect URI
- `AWS_ACCESS_KEY_ID`: AWS access key
- `AWS_SECRET_ACCESS_KEY`: AWS secret key
- `AWS_REGION`: AWS region
- `AWS_S3_BUCKET`: S3 bucket name
- `AWS_S3_CUSTOM_DOMAIN`: Custom CDN domain
- `ADMIN_EMAIL`: Default admin bootstrap email
- `ADMIN_PASSWORD`: Default admin bootstrap password
- `ADMIN_FULL_NAME`: Default admin display name
- `ADMIN_COMPARISON_LIMIT`: First-start seed for DB setting `admin_comparison_limit`
- `FIGMA_REQUEST_COOLDOWN_SECONDS`: First-start seed for DB setting `figma_request_cooldown_seconds`
- `MAX_ISSUE_PREVIEWS`: First-start seed for DB setting `max_issue_previews`
- `VITE_LOCAL_DAEMON_PROXY_TARGET`: Optional Vite dev proxy target for `/local-daemon`
- `PIXEL_PERFECT_ALLOWED_ORIGINS`: CORS allowlist for the standalone Local Device Helper

## Support

For issues and questions:
1. Check the logs: `docker-compose logs -f`
2. Review `DOCKER_BUILD_FIX.md` for build issues
3. Ensure all environment variables are set correctly
4. Verify Docker and Docker Compose versions are up to date

## License

[Add your license information here]
