# Docker Build Timeout Fix

## Problem
The Docker build was failing with a timeout error while downloading the `playwright` package (37.9 MB):
```
ReadTimeoutError: HTTPSConnectionPool(host='files.pythonhosted.org', port=443): Read timed out.
```

## Solution Applied

### 1. **Increased Pip Timeout & Retries**
Modified the Dockerfile to use extended timeout (1000 seconds) and retry settings (5 attempts):
```dockerfile
RUN pip install --no-cache-dir --timeout=1000 --retries=5 -r requirements.txt
```

### 2. **Split Package Installation**
Large packages are now installed separately first to avoid timeout on single large downloads:
- `playwright==1.48.0` (37.9 MB)
- `opencv-python-headless==4.10.0.84`
- `scikit-image==0.24.0`

### 3. **Upgraded Pip**
Added pip upgrade step for better download handling:
```dockerfile
RUN pip install --no-cache-dir --upgrade pip setuptools wheel
```

### 4. **Added .dockerignore**
Created `.dockerignore` file to reduce build context size and improve build speed.

### 5. **Build Script**
Created `build-docker.sh` with Docker BuildKit enabled for better caching and performance.

## Setup Instructions

### 1. Configure Environment Variables
First, create a `.env` file from the example:
```bash
cp env .env
# or
cp .env.example .env
```

Then edit `.env` with your actual configuration values.

For cooldown defaults, you can also seed:

```env
FIGMA_REQUEST_COOLDOWN_SECONDS=240
```

Admins can update this at runtime from Admin Panel -> Settings.

### 2. Build and Run

#### Option 1: Using the Build Script (Recommended)
```bash
./build-docker.sh
docker-compose up
```

#### Option 2: Manual Build
```bash
export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1
docker-compose build --progress=plain
docker-compose up
```

#### Option 3: Build Specific Service
```bash
docker-compose build backend
docker-compose up
```

### 3. Admin Routes

The admin UI is integrated into the main frontend bundle and is served at `/admin`.
There is no separate admin Docker service in this branch.

```bash
docker-compose up -d backend frontend db
```

Access URLs:
- Main frontend: http://localhost:5173
- Admin panel: http://localhost:5173/admin

## Additional Troubleshooting

### If timeout persists:
1. **Check your internet connection** - Ensure stable network connectivity
2. **Use a mirror** - Consider using a PyPI mirror closer to your location
3. **Increase timeout further** - Edit Dockerfile and increase `--timeout=1000` to `--timeout=2000`
4. **Build with more memory** - Allocate more resources to Docker Desktop

### Alternative: Use Pre-built Wheels
If the issue continues, you can download the problematic packages manually:
```bash
pip download playwright==1.48.0 -d ./wheels/
```
Then modify Dockerfile to install from local wheels.

## Files Modified
- `backend/Dockerfile` - Added timeout settings and split installations
- `.dockerignore` - Created to optimize build context
- `build-docker.sh` - Created build script with optimizations

## Testing
After making these changes, rebuild the Docker images:
```bash
docker-compose down
docker-compose build --no-cache
docker-compose up
```

The `--no-cache` flag ensures a fresh build without using cached layers.
