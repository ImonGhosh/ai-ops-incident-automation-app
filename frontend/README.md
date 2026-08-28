# AI-Ops Incident Dashboard

Nuxt 3, Vue, and TypeScript frontend for Phase 8 local dashboard work.

## Setup

```powershell
cd C:\IMON\Masters\Self-Learning\ai-ops-incident-automation\ai-ops-incident-automation-app\frontend
npm install
npm run dev
```

Create a local frontend environment file when the backend is not running on the
default URL:

```powershell
Copy-Item .env.example .env
```

The development server defaults to:

```text
http://127.0.0.1:3000
```

The FastAPI backend must allow this origin through `CORS_ALLOWED_ORIGINS`.

The dashboard reads the FastAPI base URL from:

```text
NUXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8000
```

This value is exposed through Nuxt public runtime config as `apiBaseUrl`.

## Dashboard Runtime

The frontend is configured as a browser-only Nuxt dashboard with `ssr: false`.
Pages should load first and then call the FastAPI backend from the browser.
This keeps local development and later static hosting independent from a Nuxt
server-side runtime.

Static output can be generated with:

```powershell
npm run generate
```

## API Types

Frontend API contracts live under `types/` and mirror the current FastAPI
Pydantic schemas. Date/time values are represented as ISO strings on the
frontend.
