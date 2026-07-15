# Pixel Perfect UI - Quick Reference Card

## 🚀 Quick Start
```bash
cp env .env              # Configure environment
./build-docker.sh        # Build images
docker-compose up -d     # Start services
```

## 🌐 Access URLs
- **Frontend**: http://localhost:5173
- **Admin Panel**: http://localhost:5173/admin
- **Backend API**: http://localhost:8000
- **API Docs**: http://localhost:8000/api/docs
- **Health Check**: http://localhost:8000/api/v1/health

## 📦 Service Management
```bash
# Start services
docker-compose up -d

# Stop services
docker-compose down

# Restart specific service
docker-compose restart backend

# View logs
docker-compose logs -f
docker-compose logs -f backend

# Check status
docker-compose ps
```

## 🔧 Development
```bash
# Backend changes (auto-reload enabled)
# Just edit files in ./backend/

# Frontend changes (hot-reload enabled)
# Just edit files in ./frontend/

# Rebuild after dependency changes
docker-compose build backend
docker-compose build frontend
```

## ✨ Comparison Feature Flags (Built-in)
- Upload design image (Figma side)
- Upload website screenshot
- Inject login script before capture
- Selector-based component screenshot mode
- App comparison target with app upload/capture flow
- Local Device Helper for Android/iOS app screenshots
- System Android backend/daemon app screenshot flow
- Download CSV of found issues

## ⚙️ Admin System Config
- Navigate to Admin Panel -> Settings
- Update free comparisons for newly registered users (DB-backed)
- Update admin comparison limit bootstrap setting (DB-backed)
- Update Figma request cooldown window in seconds (DB-backed)
- Update max issue evidence previews generated per report (DB-backed)

## 🗄️ Database
```bash
# Access PostgreSQL
docker exec -it pixel-perfect-db psql -U postgres -d pixel_perfect_ui

# Run migrations
docker-compose exec backend alembic upgrade head

# Create migration
docker-compose exec backend alembic revision --autogenerate -m "description"

# Backup
docker exec pixel-perfect-db pg_dump -U postgres pixel_perfect_ui > backup.sql

# Restore
docker exec -i pixel-perfect-db psql -U postgres pixel_perfect_ui < backup.sql
```

## 🐛 Troubleshooting
```bash
# Check logs for errors
docker-compose logs --tail=50 backend

# Restart unhealthy service
docker-compose restart backend

# Rebuild from scratch
docker-compose down -v
docker-compose build --no-cache
docker-compose up -d

# Check environment variables
docker-compose config
```

## 📝 Common Issues

### Build Timeout
- Check internet connection
- Timeout settings: 1000s with 5 retries
- See `DOCKER_BUILD_FIX.md` for details

### Port Already in Use
```bash
# Find process using port
lsof -i :8000
lsof -i :5173
lsof -i :5432

# Kill process
kill -9 <PID>
```

### Database Connection Failed
```bash
# Check database is healthy
docker-compose ps

# Wait for database to be ready
docker-compose logs db

# Verify credentials in .env
cat .env | grep POSTGRES
```

## 🔐 Environment Variables
Required in `.env`:
- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
- `DEBUG`, `API_V1_PREFIX`, `CORS_ORIGINS`
- `FRONTEND_URL`

Optional:
- SMTP settings (for emails)
- Figma OAuth (for Figma integration)
- Google OAuth (for Google sign-in)
- AWS S3 (for production storage)
- Figma cooldown seed default in backend env (`FIGMA_REQUEST_COOLDOWN_SECONDS`)
- Max issue preview seed default in backend env (`MAX_ISSUE_PREVIEWS`)
- Local Device Helper settings (`VITE_LOCAL_DAEMON_URL`, `VITE_LOCAL_DAEMON_PROXY_TARGET`, `PIXEL_PERFECT_ALLOWED_ORIGINS`)

## 📚 Documentation
- `SETUP.md` - Complete setup guide
- `DOCKER_BUILD_FIX.md` - Build troubleshooting
- `DEPLOYMENT_SUCCESS.md` - Deployment summary

## 🎯 Health Checks
```bash
# Backend health
curl http://localhost:8000/api/v1/health

# Database health
docker-compose exec db pg_isready -U postgres

# All services
docker-compose ps
```

## 🔄 Updates
```bash
# Pull latest changes
git pull origin feat/app

# Rebuild if needed
docker-compose build

# Restart services
docker-compose up -d
```

## 🧹 Cleanup
```bash
# Stop and remove containers
docker-compose down

# Remove volumes (WARNING: deletes data)
docker-compose down -v

# Clean Docker system
docker system prune -a
```

## 📊 Monitoring
```bash
# Resource usage
docker stats

# Container processes
docker-compose top

# Disk usage
docker system df
```

---
**Version**: 2.0.0
**Last Updated**: July 9, 2026
