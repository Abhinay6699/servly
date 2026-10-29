# Servly — Intelligent On-Demand Service Platform

[![API Health](https://img.shields.io/badge/API-FastAPI%200.110+-009688.svg?logo=fastapi&logoColor=white)](http://localhost:8000/docs)
[![Python Version](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-blue.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%20%7C%20Supabase-3ECF8E.svg?logo=supabase&logoColor=white)](https://supabase.com)
[![Auth](https://img.shields.io/badge/Auth-Firebase%20Admin%20SDK-FFCA28.svg?logo=firebase&logoColor=black)](https://firebase.google.com)
[![Tests](https://img.shields.io/badge/Tests-18%20Passed%20(pytest)-success.svg)](backend/tests/)

Servly is a full-stack, on-demand dispatch and service fulfillment platform connecting customers with trusted, pre-vetted professionals for automotive and home emergency repairs (Roadside Assistance, Electricians, Plumbers, HVAC, and Carpenters).

---

## Architecture Overview

```
                                      ┌────────────────────────────────────────┐
                                      │            Client Browser              │
                                      │  (HTML5 / TailwindCSS / Vanilla JS)   │
                                      └───────┬────────────────────────┬───────┘
                                              │ HTTP REST              │ WebSocket
                                              ▼                        ▼
                                      ┌────────────────────────────────────────┐
                                      │             FastAPI Backend            │
                                      │          (Port 8000 / ASGI)            │
                                      └───┬────────────┬─────────────┬─────────┘
                                          │            │             │
                    ┌─────────────────────┘            │             └─────────────────────┐
                    ▼                                  ▼                                   ▼
         ┌──────────────────────┐           ┌──────────────────────┐            ┌──────────────────────┐
         │ Firebase Admin SDK   │           │ Scikit-Learn Engine  │            │ Database Layer       │
         │ - Token Verification │           │ - Gradient Boosting  │            │ - Supabase PostgREST │
         │ - Role Authorization │           │ - MAE: 2.24 min      │            │ - SQLite Fallback    │
         │ - Session Security   │           │ - ETA Inference      │            │ - Concurrency Locks  │
         └──────────────────────┘           └──────────────────────┘            └──────────────────────┘
```

---

## Core Capabilities

1. **Smart Multi-Factor Assignment**:
   - Scores candidate specialists based on category skill match, reliability score ($40\%$), customer rating ($30\%$), current active workload ($20\%$), and proximity ($10\%$).
   - Atomic concurrency guard (`asyncio.Lock`) prevents double-booking and race-condition acceptance.

2. **ML ETA Prediction Engine**:
   - `scikit-learn` trained regression pipeline using distance, hour of day, and traffic conditions.
   - Evaluated accuracy: **MAE = 2.24 minutes**, **RMSE = 2.73 minutes**, **$R^2 = 0.996$**.
   - Built-in mathematical fallback for offline / degraded scenarios.

3. **Dual-Mode Resilient Database Layer**:
   - Direct PostgREST integration with Supabase PostgreSQL.
   - Transparent, automatic SQLite fallback (`backend/servly_local.db`) with full schema emulation and seed data if Supabase free-tier project is paused or offline.

4. **Real-Time WebSocket Tracking**:
   - Live bidirectional updates on `/api/v1/ws/{request_id}` with token query authentication.
   - Initial state push on connect and instant broadcasts upon lifecycle state changes.

5. **Lifecycle State Machine**:
   - Strict transition enforcement:
     `Requested` $\rightarrow$ `Assigned` $\rightarrow$ `Accepted` $\rightarrow$ `En Route` $\rightarrow$ `In Progress` $\rightarrow$ `Completed` (or `Cancelled`).
   - Protected against out-of-order transitions, duplicate cancellations, or tampering.

6. **Role-Based Authorization**:
   - Firebase ID tokens verified server-side with Firebase Admin SDK.
   - Customers can only view and cancel their own requests.
   - Specialists can only view and transition jobs assigned to them.

---

## Service Catalog

| Category Code | Display Name | Base Fee | Typical Response |
| :--- | :--- | :--- | :--- |
| **`Roadside`** | Roadside Assistance | $49.99 | 15–30 mins |
| **`Electrician`** | Emergency Electrician | $59.99 | 20–45 mins |
| **`Plumber`** | Plumbing Specialist | $54.99 | 20–40 mins |
| **`HVAC`** | Heating & Air Conditioning | $69.99 | 30–60 mins |
| **`Carpenter`** | Carpentry & Locksmith | $44.99 | 25–50 mins |
| **`General`** | General Technical Maintenance | $39.99 | 30–60 mins |

---

## Quick Start (Local Development)

### 1. Prerequisites
- Python 3.10+ installed
- Node.js or Python `http.server` for static frontend serving

### 2. Setup Virtual Environment
```bash
cd backend
python -m venv venv

# Windows
.\venv\Scripts\activate

# macOS / Linux
source venv/bin/activate

pip install -r requirements.txt
```

### 3. Launching
On Windows, double-click `start_app.bat` or run:
```cmd
start_app.bat
```

Or start manually:
```bash
# Terminal 1: Backend
cd backend
uvicorn main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2: Frontend
cd frontend
python -m http.server 8080
```
- Open Frontend: `http://localhost:8080/auth.html`
- Interactive API Docs (Swagger): `http://localhost:8000/docs`
- Health Diagnostics: `http://localhost:8000/health`

---

## Automated Test Suite

Servly includes an automated test suite verifying 18 critical scenarios:
```bash
cd backend
pytest tests/test_api_suite.py -v
```

### Test Coverage Highlights:
- System and diagnostic health probes (`/health`, `/api/v1/health`)
- Service catalog querying
- ML ETA prediction, edge-case bounds clamping, and mathematical fallbacks
- Server-side auth token guards and 401 unauthenticated rejections
- User synchronization from Firebase identity
- Service request creation with smart helper assignment
- Assignment ranking algorithms and incompatible skill rejection
- Lifecycle state transitions and invalid transition rejection (400 Bad Request)
- User cancellation workflows and duplicate cancellation prevention
- Helper dashboard metrics, availability toggling, and profile lookups

---

## Production Deployment

### Option A: Docker & Docker Compose (Recommended)

Run the full stack with container healthchecks:
```bash
docker-compose up --build -d
```
- Frontend available at `http://localhost:8080`
- Backend API available at `http://localhost:8000`

### Option B: Cloud Application Platforms (Render / Fly.io / Railway / Cloud Run)

1. **Deploy Backend**:
   - Root directory: `./backend`
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
   - Set Environment Variables:
     - `SUPABASE_URL`: Your live Supabase URL
     - `SUPABASE_KEY`: Supabase Service Role Secret Key
     - `CORS_ORIGINS`: Your production frontend domain URL

2. **Deploy Frontend (Vercel / Netlify / Firebase Hosting)**:
   - Root directory: `./frontend`
   - Framework preset: Other / Static HTML
   - Set environment / config for API: `window.SERVLY_API_URL = "https://your-backend-api.onrender.com/api/v1"`

### Option C: Supabase PostgreSQL Setup
If configuring a fresh Supabase database:
1. Open the [Supabase Dashboard](https://supabase.com/dashboard).
2. Go to the SQL Editor.
3. Run the complete migration script: `backend/migrations/001_initial_schema.sql`.
4. Ensure Row Level Security (RLS) is enabled and service-role secret key is added to backend `.env`.

---

## API Reference Summary

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Diagnostic and database health probe | No |
| `GET` | `/api/v1/services` | Active service category catalog | No |
| `POST` | `/api/v1/predict-eta` | ML-based arrival estimate | No |
| `POST` | `/api/v1/sync-user` | Sync Firebase user profile to database | Yes (Bearer) |
| `POST` | `/api/v1/create-request` | Create service request + smart assignment | Yes (Bearer) |
| `GET` | `/api/v1/requests` | List user's service requests | Yes (Bearer) |
| `GET` | `/api/v1/request/{id}` | Get request details with authorization check | Yes (Bearer) |
| `PUT/POST` | `/api/v1/update-status` | Advance request status (state machine) | Yes (Bearer) |
| `PUT/POST` | `/api/v1/cancel-request` | Cancel pending request & free helper | Yes (Bearer) |
| `PUT/POST` | `/api/v1/accept-request` | Helper accepts an assigned job | Yes (Bearer) |
| `PUT/POST` | `/api/v1/complete-job` | Helper marks job completed | Yes (Bearer) |
| `PUT/POST` | `/api/v1/update-availability` | Toggle helper availability status | Yes (Bearer) |
| `GET` | `/api/v1/helper-dashboard/{name}` | Helper dashboard metrics | Yes (Bearer) |
| `WS` | `/api/v1/ws/{request_id}` | Real-time WebSocket status push | Yes (Token param) |

---

## License & Security
- All sensitive credentials are kept strictly in environment variables and are excluded from version control via `.gitignore`.
- Row-Level Security policies are applied to all database tables.
- Authentication tokens are validated server-side using the Firebase Admin SDK.
