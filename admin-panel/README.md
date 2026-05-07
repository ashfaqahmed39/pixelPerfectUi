# Admin Panel

Standalone admin frontend for managing users and comparison quotas.

This app is focused on administration only. Core comparison features such as Figma/website upload modes, login script injection, selector-based screenshot capture, and CSV issue download are part of the main frontend (`frontend/`).

## Backend APIs Used

- `POST /api/v1/auth/login`
- `GET /api/v1/auth/me`
- `GET /api/v1/admin/users`
- `POST /api/v1/admin/users`
- `GET /api/v1/admin/users/{user_id}`
- `PUT /api/v1/admin/users/{user_id}`
- `PUT /api/v1/admin/users/{user_id}/password`
- `PATCH /api/v1/admin/users/{user_id}/status`
- `PATCH /api/v1/admin/users/{user_id}/comparison-limit`
- `GET /api/v1/admin/config`
- `PUT /api/v1/admin/config`

## Settings Management

Admin Panel -> Settings now manages backend DB runtime configuration:

- `free_comparisons_for_new_user`
- `admin_comparison_limit`
- `figma_request_cooldown_seconds`

Environment variables are used as initial seed values on first startup.

## Environment

Copy `.env.example` to `.env` and adjust values:

```bash
cp admin-panel/.env.example admin-panel/.env
```

- `VITE_ADMIN_PORT`: local dev port for admin panel (default `4173`)
- `VITE_API_BASE_URL`: backend API base (`http://localhost:8000/api/v1`)
- `VITE_AUTH_TOKEN_KEY`: localStorage key for admin token

## Run without Docker

```bash
cd admin-panel
npm install
npm run dev
```

Open `http://localhost:4173`.

## CORS Notes

Ensure backend `CORS_ORIGINS` includes admin panel origin:

```env
CORS_ORIGINS=["http://localhost:5173","http://localhost:4173","http://localhost:3000","https://pixelperfectui.io"]
```

## Run with Docker Compose

From repository root:

```bash
docker compose up admin-panel backend db
```

Open `http://localhost:4173`.

## Build

```bash
cd admin-panel
npm run build
npm run preview
```
