.PHONY: help up down build clean restart logs test shell-backend shell-frontend db-migrate db-shell ps health install dev prod stop-all prune

# Default target
.DEFAULT_GOAL := help

# Colors for output
CYAN := \033[0;36m
GREEN := \033[0;32m
YELLOW := \033[0;33m
RED := \033[0;31m
NC := \033[0m # No Color

help: ## Show this help message
	@echo "$(CYAN)Pixel Perfect UI - Development Commands$(NC)"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(NC) %s\n", $$1, $$2}'
	@echo ""

# === Docker Compose Commands ===

up: ## Start all services in detached mode
	@echo "$(CYAN)Starting services...$(NC)"
	docker-compose up -d
	@echo "$(GREEN)✓ Services started$(NC)"
	@$(MAKE) --no-print-directory health

down: ## Stop all services
	@echo "$(CYAN)Stopping services...$(NC)"
	docker-compose down
	@echo "$(GREEN)✓ Services stopped$(NC)"

build: ## Build all Docker images
	@echo "$(CYAN)Building images...$(NC)"
	docker-compose build
	@echo "$(GREEN)✓ Images built$(NC)"

rebuild: ## Rebuild images without cache
	@echo "$(CYAN)Rebuilding images from scratch...$(NC)"
	docker-compose build --no-cache
	@echo "$(GREEN)✓ Images rebuilt$(NC)"

restart: ## Restart all services
	@echo "$(CYAN)Restarting services...$(NC)"
	docker-compose restart
	@echo "$(GREEN)✓ Services restarted$(NC)"

restart-backend: ## Restart only backend service
	@echo "$(CYAN)Restarting backend...$(NC)"
	docker-compose restart backend
	@echo "$(GREEN)✓ Backend restarted$(NC)"

restart-frontend: ## Restart only frontend service
	@echo "$(CYAN)Restarting frontend...$(NC)"
	docker-compose restart frontend
	@echo "$(GREEN)✓ Frontend restarted$(NC)"

logs: ## Tail logs from all services
	docker-compose logs -f

logs-backend: ## Tail backend logs
	docker-compose logs -f backend

logs-frontend: ## Tail frontend logs
	docker-compose logs -f frontend

logs-db: ## Tail database logs
	docker-compose logs -f db

ps: ## Show running containers
	@docker-compose ps

# === Development Environment ===

dev: build up ## Build and start development environment
	@echo "$(GREEN)✓ Development environment ready$(NC)"
	@echo ""
	@echo "Frontend: http://localhost:3000"
	@echo "Backend:  http://localhost:8000"
	@echo "API Docs: http://localhost:8000/docs"

stop: down ## Alias for down

clean: ## Remove containers, volumes, and orphans
	@echo "$(CYAN)Cleaning up...$(NC)"
	docker-compose down -v --remove-orphans
	@echo "$(GREEN)✓ Cleanup complete$(NC)"

prune: clean ## Deep clean: remove everything including images
	@echo "$(YELLOW)Warning: This will remove images$(NC)"
	@read -p "Continue? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		docker-compose down -v --remove-orphans --rmi all; \
		echo "$(GREEN)✓ Deep clean complete$(NC)"; \
	fi

# === Shell Access ===

shell-backend: ## Open shell in backend container
	docker exec -it pixel-perfect-backend /bin/bash

shell-frontend: ## Open shell in frontend container
	docker exec -it pixel-perfect-frontend /bin/sh

shell-db: ## Open shell in database container
	docker exec -it pixel-perfect-db /bin/bash

# === Database Commands ===

db-shell: ## Open PostgreSQL shell
	docker exec -it pixel-perfect-db psql -U pixelperfect -d pixelperfect

db-migrate: ## Run database migrations
	docker exec pixel-perfect-backend alembic upgrade head

db-migrate-create: ## Create a new migration (use MESSAGE="description")
	@if [ -z "$(MESSAGE)" ]; then \
		echo "$(RED)Error: MESSAGE required. Usage: make db-migrate-create MESSAGE=\"your message\"$(NC)"; \
		exit 1; \
	fi
	docker exec pixel-perfect-backend alembic revision --autogenerate -m "$(MESSAGE)"

db-downgrade: ## Downgrade database by one revision
	docker exec pixel-perfect-backend alembic downgrade -1

db-reset: ## Drop and recreate database (WARNING: destructive)
	@echo "$(RED)WARNING: This will DELETE ALL DATA$(NC)"
	@read -p "Continue? [y/N] " -n 1 -r; \
	echo; \
	if [[ $$REPLY =~ ^[Yy]$$ ]]; then \
		docker exec pixel-perfect-db psql -U pixelperfect -d postgres -c "DROP DATABASE IF EXISTS pixelperfect;"; \
		docker exec pixel-perfect-db psql -U pixelperfect -d postgres -c "CREATE DATABASE pixelperfect;"; \
		$(MAKE) db-migrate; \
		echo "$(GREEN)✓ Database reset complete$(NC)"; \
	fi

# === Testing ===

test: ## Run backend tests
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m pytest tests/ -v"

test-quick: ## Run backend tests (quiet mode)
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m pytest tests/ -q"

test-coverage: ## Run tests with coverage report
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m pytest tests/ --cov=app --cov-report=html --cov-report=term"

test-harness: ## Run mutation harness
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m tests.harness.run --pages all"

test-harness-auth: ## Run harness on auth page only
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m tests.harness.run --pages auth"

# === Frontend Commands ===

frontend-install: ## Install frontend dependencies
	docker exec pixel-perfect-frontend npm install

frontend-build: ## Build frontend for production
	docker exec pixel-perfect-frontend npm run build

frontend-lint: ## Lint frontend code
	docker exec pixel-perfect-frontend npm run lint

frontend-type-check: ## Type check frontend
	docker exec pixel-perfect-frontend npm run type-check

# === Backend Commands ===

backend-format: ## Format backend code with black
	docker exec pixel-perfect-backend black /app/app /app/tests

backend-lint: ## Lint backend code
	docker exec pixel-perfect-backend flake8 /app/app /app/tests --max-line-length=120

# === Installation ===

install: ## Initial setup: build and start with migrations
	@echo "$(CYAN)Setting up Pixel Perfect UI...$(NC)"
	@$(MAKE) --no-print-directory build
	@$(MAKE) --no-print-directory up
	@sleep 5
	@$(MAKE) --no-print-directory db-migrate
	@echo ""
	@echo "$(GREEN)✓ Setup complete!$(NC)"
	@echo ""
	@echo "Frontend: http://localhost:3000"
	@echo "Backend:  http://localhost:8000"
	@echo "API Docs: http://localhost:8000/docs"

# === Health Check ===

health: ## Check service health
	@echo "$(CYAN)Checking services...$(NC)"
	@sleep 2
	@if curl -s http://localhost:8000/health > /dev/null 2>&1; then \
		echo "$(GREEN)✓ Backend: healthy$(NC)"; \
	else \
		echo "$(YELLOW)⚠ Backend: not ready$(NC)"; \
	fi
	@if curl -s http://localhost:3000 > /dev/null 2>&1; then \
		echo "$(GREEN)✓ Frontend: healthy$(NC)"; \
	else \
		echo "$(YELLOW)⚠ Frontend: not ready$(NC)"; \
	fi

# === Utility ===

stop-all: ## Stop all Docker containers (not just this project)
	@echo "$(YELLOW)Stopping ALL Docker containers...$(NC)"
	docker stop $$(docker ps -aq) 2>/dev/null || echo "No containers running"

replay-job: ## Replay a comparison job (use JOB_ID=xxx)
	@if [ -z "$(JOB_ID)" ]; then \
		echo "$(RED)Error: JOB_ID required. Usage: make replay-job JOB_ID=6ac7e859$(NC)"; \
		exit 1; \
	fi
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m scripts.replay_job $(JOB_ID) --include-visual"

check-markers: ## Check marker placement for a job (use JOB_ID=xxx)
	@if [ -z "$(JOB_ID)" ]; then \
		echo "$(RED)Error: JOB_ID required. Usage: make check-markers JOB_ID=6ac7e859$(NC)"; \
		exit 1; \
	fi
	docker exec pixel-perfect-backend sh -c "cd /app && PYTHONPATH=/app python -m scripts.check_markers $(JOB_ID)"
