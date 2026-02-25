#!/bin/bash

# Docker build script with optimizations for slow networks
# This script builds the Docker images with proper settings

set -e

echo "Building Pixel Perfect UI Docker images..."
echo "==========================================="

# Set Docker buildkit for better caching and performance
export DOCKER_BUILDKIT=1
export COMPOSE_DOCKER_CLI_BUILD=1

# Build with docker-compose
# Using --build-arg to pass network timeout settings
docker-compose build \
  --build-arg BUILDKIT_INLINE_CACHE=1 \
  --progress=plain

echo ""
echo "Build completed successfully!"
echo "To start the services, run: docker-compose up"
