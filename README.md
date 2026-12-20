# AccessRoute — Accessible Campus Navigation & Audit Platform (Phase 2)

AccessRoute provides step-free, slope-aware, turn-by-turn accessible navigation for wheelchair users across **5 surveyed campus buildings**, live barrier reporting with photo evidence & WebSocket staff dispatch, a **10-item Sugamya Bharat accessibility audit with ReportLab PDF export**, **Role-Based Access Control (RBAC)**, and **trilingual English / Telugu (తెలుగు) / Hindi (हिन्दी) UI & Text-to-Speech**, alongside an isolated **VisionRoute Blind Navigation** hazard map.

---

## Core Capabilities (R1 – R5 & NFR)

| Requirement | Implemented Capabilities |
|---|---|
| **R1 — Accessible Campus Routing** | 5-building graph (Academic Block A, Central Library B, Engineering Labs C, Student Union D, Auditorium & Hostel E) with **34 nodes** & **39 edges** (ramps, lifts, kerbs, corridors, doors, stairs). **A\*** pathfinder avoids stairs and enforces user slope tolerances including **1:12 Standard (`8.3%`)**, speaks turn-by-turn steps aloud, and includes indoor–outdoor lift transitions. |
| **R2 — Barrier Reporting & Auto-Rerouting** | Authenticated barrier reporting with required photo attachment (`POST /api/barriers/report`), sub-second route recalculation (`< 5s`), **24-hour automatic expiry** unless confirmed active (`POST /api/barriers/{id}/confirm`), and instant **WebSocket** dispatch (`/ws/notifications`) with photo + location to Facility Staff & Admin. |
| **R3 — Verification, Audits & Analytics** | Facility Staff / Admin verify, reject, or resolve barriers (`PATCH /api/barriers/{id}/verify`), maintain **10 Sugamya Bharat checklist items per building** (`PUT /api/buildings/{id}/audit/{item}`), download management **ReportLab PDF** audit reports (`GET /api/audit-report.pdf`), and track route usage analytics (`GET /api/analytics`). |
| **R4 — RBAC & Location Data Security** | Strict roles (`wheelchair_user`, `facility_staff`, `admin`) returning **HTTP 401/403**, **bcrypt** password hashing, **HS256 JWT** secrets read solely from `.env`, Pydantic/type input validation, sliding-window rate limiting (**HTTP 429** + `Retry-After`), masked IPs, sanitized error responses, and **Admin-only audit logs** (`GET /api/audit-logs`). |
| **R5 — Trilingual Web App & Accessibility** | Full **English**, **Telugu (`te-IN`)**, and **Hindi (`hi-IN`)** translations & voice output (`Web Speech API`), **360px phone layout** with zero horizontal scrolling, high-contrast semantic controls, and a replayable **5-step onboarding** guide. |
| **NFR — Performance, Tests & Setup** | Sub-5s rerouting verified via `perf_benchmark.py`, automated backend/Phase-2 suite (`pytest --cov`) & browser E2E suite, one-command Docker Compose or native startup scripts. |

---

## Demo Roles & Credentials

| Role | Username | Password | Allowed Capabilities |
|---|---|---|---|
| Wheelchair User | `wheelchair` | `Wheelchair@123` | Navigate A*, report & confirm barriers with photo (`403` on admin/staff actions) |
| Facility Staff | `staff` | `Staff@123` | Barrier verify/reject/resolve, WS notifications, 10-item audits, PDF export, analytics (`403` on admin security logs & permanent edge edits) |
| Campus Admin | `admin` | `Admin@123` | Full staff rights + infrastructure edge overrides + security audit logs (`/api/audit-logs`) |

---

## One-Command Startup

### Option A — Windows PowerShell
```powershell
.\start.ps1
```

### Option B — Linux / macOS
```bash
chmod +x start.sh && ./start.sh
```

### Option C — Docker Compose
```bash
cp .env.example .env
docker compose up --build -d
```

Open in your browser:
- **Wheelchair User Navigator (EN/TE/HI + 360px Mobile):** `http://localhost:8080/user.html`
- **Staff & Admin Console:** `http://localhost:8080/index.html`
- **Blind Navigation (Isolated VisionRoute Layer):** `http://localhost:8080/visionroute.html`

---

## Environment Variables (`.env`)

Copy `.env.example` to `.env` before running:

| Variable | Default | Purpose |
|---|---|---|
| `ACCESSROUTE_JWT_SECRET` | *(set securely in `.env`)* | Signing secret for HS256 JWT tokens |
| `ACCESSROUTE_JWT_EXPIRY_HOURS` | `12` | JWT session lifetime in hours |
| `ACCESSROUTE_BARRIER_TTL_HOURS` | `24` | Auto-expiry window for unconfirmed barrier reports |
| `ACCESSROUTE_RATE_LIMIT_PER_MIN` | `120` | General API sliding-window request limit (returns `429`) |
| `ACCESSROUTE_AUTH_RATE_LIMIT_PER_MIN` | `30` | Login endpoint strict rate limit (returns `429`) |
| `ACCESSROUTE_DB_PATH` | `accessroute.db` | Path to SQLite database |
| `ACCESSROUTE_HOST` | `0.0.0.0` | Server bind address |
| `ACCESSROUTE_PORT` | `8080` | HTTP / WebSocket server port |

---

## Automated Tests & Performance Benchmark

```bash
# 1. Automated backend unit & Phase-2 integration tests with coverage (>= 60%)
pytest --cov --cov-report=term-missing

# 2. A* dynamic rerouting latency benchmark (< 5 seconds NFR)
python perf_benchmark.py

# 3. End-to-End Browser Verification (Desktop + 360px phone + WCAG/accessibility check)
python tests/test_e2e_browser.py
python tests/test_phase2_e2e.py
```
