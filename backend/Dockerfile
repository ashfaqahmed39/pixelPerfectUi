FROM python:3.11-slim-bookworm

# Set environment variables
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# Increase Playwright CDN timeout for slow/unreliable networks during build
ENV PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=300000

# Set working directory
WORKDIR /app

# Install system dependencies for Playwright, image processing, and PostgreSQL
# Note: We install all Playwright deps manually to avoid install-deps issues on ARM64
RUN apt-get update && apt-get install -y \
    wget \
    curl \
    gnupg \
    ca-certificates \
    # Fonts (using available packages in bookworm)
    fonts-liberation \
    fonts-freefont-ttf \
    fonts-unifont \
    fontconfig \
    # Playwright/Chromium dependencies
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libatspi2.0-0 \
    libcairo2 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libexpat1 \
    libgbm1 \
    libglib2.0-0 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libwayland-client0 \
    libx11-6 \
    libx11-xcb1 \
    libxcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxkbcommon0 \
    libxrandr2 \
    libxshmfence1 \
    xdg-utils \
    libu2f-udev \
    libvulkan1 \
    # PostgreSQL
    libpq-dev \
    gcc \
    && rm -rf /var/lib/apt/lists/* \
    && fc-cache -f -v

# Install Stable Chrome only where Google's repository supports it. ARM64 uses
# bundled Playwright Chromium through the separately configurable fallback.
RUN apt-get update \
    && apt-get install -y --no-install-recommends xvfb age \
    && if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
         install -d -m 0755 /etc/apt/keyrings; \
         curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
           | gpg --dearmor -o /etc/apt/keyrings/google-chrome.gpg; \
         echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
           > /etc/apt/sources.list.d/google-chrome.list; \
         apt-get update; \
         apt-get install -y --no-install-recommends google-chrome-stable; \
       fi \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements
COPY requirements.txt .

# Upgrade pip to latest version for better download handling
RUN pip install --no-cache-dir --upgrade pip setuptools wheel

# Install Python dependencies with increased timeout and retries
# Install large packages separately first to avoid timeout issues
RUN pip install --no-cache-dir --timeout=1000 --retries=5 \
    playwright==1.48.0 \
    opencv-python-headless==4.10.0.84 \
    scikit-image==0.24.0

# Install remaining dependencies
RUN pip install --no-cache-dir --timeout=1000 --retries=5 -r requirements.txt

# Install Playwright browsers (skip install-deps as we installed manually)
# Retry to handle transient CDN/DNS failures. Do not fail image build if all retries fail;
# the app startup path also attempts browser installation with check=False.
RUN set -eux; \
    success=0; \
    for attempt in 1 2 3 4 5; do \
      echo "Playwright chromium install attempt ${attempt}/5"; \
      if playwright install chromium; then \
        success=1; \
        break; \
      fi; \
      sleep $((attempt * 15)); \
    done; \
    if [ "$success" -ne 1 ]; then \
      echo "WARNING: Playwright Chromium download failed during image build. Continuing."; \
    fi

# xvfb-run uses xauth to create its temporary display authorization file.
RUN apt-get update \
    && apt-get install -y --no-install-recommends xauth \
    && rm -rf /var/lib/apt/lists/*

# Copy application code
COPY . .

# Create necessary directories
RUN mkdir -p uploads outputs static data

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

# Run application
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
