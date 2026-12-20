# AccessRoute — Verification & Evidence Report (`EVIDENCE.md`)

**Date:** 2026-12-20  
**Repository:** `accessroute` (Starlette/Uvicorn + SQLite + NumPy/SciPy/Pillow + ReportLab + Vanilla HTML/CSS/JS)  
**Git HEAD:** `6f334ff` (`docs: add formal project documentation report`) — note: current working tree includes Phase-2, open-access, trilingual, Age Group, Map Editor, Add Map, Security Key, and first-time Admin password updates described below.

> **Security note:** Zero plaintext passwords, JWT secrets, or Security Keys are committed or bundled in this repository, zip archives, or this file. Runtime secrets live exclusively in local `.env` (documented via `.env.example`).

---

## 1. Architecture & Codebase Inventory (Measured)

| Module / File | Lines | Size (bytes) | Role |
|---|---:|---:|---|
| `server.py` | 1,590 | 62,314 | Starlette HTTP/WebSocket server, REST APIs, Map Security Key & Admin password endpoints |
| `db.py` | 2,455 | 119,384 | SQLite schema, migrations, A* pathfinding, multi-map snapshots, barriers, audits, users |
| `auth.py` | 237 | 8,267 | `bcrypt` hashing, `HS256` JWT tokens, `hmac.compare_digest` key check, IP masking, rate limiter |
| `audit_pdf.py` | 220 | 8,976 | ReportLab PDF generator for Sugamya Bharat 10-item campus accessibility audits |
| `vision_cv.py` | 933 | 38,989 | Server-side computer vision analyzer (NumPy + SciPy + Pillow) for VisionRoute |
| `index.html` | 1,177 | 76,865 | Staff & Admin Console, Map Editor, Add Map modal, Map Security Verification modal |
| `user.html` | 682 | 30,284 | Mobile-first (360px) Wheelchair Navigator with onboarding & trilingual TTS |
| `visionroute.html` | 383 | 27,209 | VisionRoute Blind Navigation portal (live blind map beside controls, age-group TTS) |
| `qr.html` | 892 | 39,219 | Mobile QR code launcher with LAN IP discovery |
| `app.js` | 2,382 | 122,867 | Admin console, Map Editor CRUD, Add Map & unlock/password change state machine |
| `user.js` | 705 | 34,078 | Wheelchair routing UI, EN/TE/HI speech, voice age-group sync, 5-step onboarding |
| `visionroute.js` | 2,311 | 139,328 | Language selector (Vol+/Vol-/Power 2s), camera/prototype CV, isolated blind hazard memory |
| `shared-campus.js` | 1,019 | 64,943 | Shared campus graph, SVG renderer, A* fallback, auth/API helper |
| `i18n.js` | 2,459 | 216,577 | Full English (`en`), Telugu (`te`), and Hindi (`hi`) dictionary & DOM translator |
| `style.css` | 2,320 | 64,596 | Responsive styles across desktop and `360px` phone viewports |

### SQLite Database State (`accessroute.db`, 15 tables)
Measured directly via read-only `sqlite3` inspection:
- `campus_buildings`: **5** (`bldg-academic`, `bldg-library`, `bldg-labs`, `bldg-union`, `bldg-auditorium`)
- `campus_nodes`: **34**
- `campus_edges`: **39**
- `facilities`: **11**
- `building_audits`: **50** (10 Sugamya Bharat items × 5 buildings)
- `campus_maps`: **1** default active snapshot (`main-campus`) + `app_settings` (**1** row)
- `users`: **2** (bcrypt-hashed Admin & Facility Staff seeded from `.env`)
- Additional tables: `active_barriers`, `barrier_history`, `obstacle_observations`, `route_usage_logs`, `staff_notifications`, `assistance_requests`, `audit_logs` (751 rows at capture time)

### Live Sugamya Bharat Scores (`GET /api/buildings`, HTTP 200)
- `bldg-academic` — Block A: Main Academic Block: **95.0**
- `bldg-library` — Block B: Central Library Complex: **95.0**
- `bldg-labs` — Block C: Science & Seminar Wing: **90.0**
- `bldg-union` — Block D: Student Union & Cafeteria: **95.0**
- `bldg-auditorium` — Block E: Auditorium & Hostel Annex: **95.0**

### Live Health & PDF Checks (`http://localhost:8080`)
- `GET /api/health` → **HTTP 200**: `status: "online"`, `openAccess: true`, `mapEditProtected: true`, `routingAlgorithm: "A*"`, `cvEngine: "Python NumPy + SciPy + Pillow (+ optional client COCO-SSD)"`
- `GET /api/audit-report.pdf` → **HTTP 200**, **4,514 bytes** valid PDF stream

---

## 2. Requirements Coverage Map

| Area | Evidence in Code & Runtime |
|---|---|
| **R1 — Accessible Campus Routing** | 5-building graph (34 nodes, 39 edges) with ramps, lifts, kerbs, doors, stairs; `db.compute_accessible_route()` enforces step-free & slope limits (e.g., 1:12 / `8.3%`); spoken turn-by-turn directions (`Web Speech API`). |
| **R2 — Barrier Reporting & Rerouting** | Photo barrier reports, WebSocket `/ws/notifications` dispatch, 24h TTL (`ACCESSROUTE_BARRIER_TTL_HOURS`), sub-20ms A* rerouting (see Section 3). |
| **R3 — Audits, Analytics & PDF** | 10-item Sugamya Bharat checklist per building (`building_audits`), ReportLab PDF export (`/api/audit-report.pdf`), route usage logging (`route_usage_logs`). |
| **R4 — Security & Auth Controls** | Open read navigation for general campus users, strict protection on map mutations (`_require_map_auth` requiring Admin/Staff JWT or `X-Security-Key` → `HTTP 401`), `bcrypt` password hashing, `hmac.compare_digest` key checks, sliding-window rate limiting (`HTTP 429`), masked IPs & redacted audit logs, **first-time Admin password setup** (`POST /api/auth/admin-first-time-setup`) and **Admin-only logged-in password change** (`POST /api/auth/change-password`). |
| **R5 — EN / Telugu / Hindi & Mobile** | `i18n.js` trilingual translation across all screens, `te-IN` / `hi-IN` / `en` TTS, Voice Assistance Age Group category (**Children**, **Elder**, **Old People 60+**), `360px` zero horizontal overflow (`scrollWidth=360`). |
| **Dual-Map Blind Isolation** | `obstacle_observations` (`nav_mode='blind'`) and `active_barriers` (`scope IN ('wheelchair','blind')`) keep VisionRoute pit/rock/fluid detections isolated from wheelchair routes; VisionRoute always shows the dedicated blind map beside controls without manual report button box. |
| **Multi-Map Editor & Add Map** | Interactive SVG Map Editor (`#screen-map-editor`) with presets, click-to-place `(X, Y)`, drag-to-move landmarks, auto-distance edges, and `campus_maps` multi-map switching/creation/deletion gated by `#map-unlock-modal`. |

---

## 3. Executed Verification Results (2026-12-20)

### 3.1 A* Rerouting Performance Benchmark (`python perf_benchmark.py`)
Ran against an isolated temporary SQLite database (**200 iterations per scenario**, exit code `0`):

| Scenario | Distance | Avg | p95 | Max | Target |
|---|---:|---:|---:|---:|---:|
| Block A → Seminar Hall (lift OK) | 113.0 m | 1.710 ms | 3.003 ms | 5.637 ms | < 5,000 ms |
| Block A → Seminar Hall (lift blocked) | 138.0 m | 1.362 ms | 1.681 ms | 3.121 ms | < 5,000 ms |
| Block A → Lib Reading Hall (lift ref) | 0 m (refused) | 1.423 ms | 1.812 ms | 2.838 ms | < 5,000 ms |
| Block A → Hostel Study (multi-building) | 163.0 m | 1.398 ms | 1.775 ms | 2.420 ms | < 5,000 ms |
| Auditorium → Seminar Hall (5-bldg reroute) | 162.0 m | 1.687 ms | 3.114 ms | 9.637 ms | < 5,000 ms |
| **R2 DB Barrier Insert + Campus Reload + A* Reroute** | 138.0 m | — | — | **17.94 ms** | **< 5,000 ms** |

Result: **PASS** — worst-case end-to-end DB barrier insert + reload + A* reroute = **17.94 ms** (~278× faster than the 5,000 ms NFR limit).

### 3.2 Multi-Map & Security Key Verification (`verify_add_map_auth.py`)
Exit code `0`, `JS_ERRORS: []`:
- Open read (`GET /api/campus`, `GET /api/maps`) and `GET /api/auth/me` return `HTTP 200` (`authenticated: false` when locked).
- Unauthenticated `POST /api/maps`, `POST /api/nodes`, `POST /api/edges` return `HTTP 401`.
- Wrong Security Key and wrong password return `HTTP 401`.
- Admin sign-in, Staff sign-in, and Security Key unlock succeed (`bcrypt` / `hmac` verified).
- Multi-map round-trip verified: created `test-north-wing`, added custom ramp landmark, restored `main-campus` (**34 nodes, 39 edges**), deleted test map.
- Zero secrets leaked across `*.html` and `*.js`.
- Headless Chrome flow (`Add Map` → `#map-unlock-modal` → Security Key → auto-open `#add-map-modal`) passed and visually inspected.

### 3.3 First-Time Admin Setup & Logged-In Password Change (`verify_admin_pw_flow.py`)
Exit code `0`, `JS_ERRORS: []`:
- Initial `GET /api/auth/me` reports `adminNeedsSetup: true`.
- Unauthenticated `POST /api/auth/change-password` returns `HTTP 401`.
- Facility Staff and Security Key sessions rejected on `POST /api/auth/change-password` with `HTTP 403`.
- First-time setup rejects wrong initial password (`401`) and mismatch (`400`), succeeds once, and rejects repeat invocation (`409`).
- Logged-in Admin password change updates bcrypt hash and invalidates old password.
- Zero plaintext passwords found in `*.html`, `*.js`, or `audit_logs`.
- Mobile viewport check: **`360px` width → `scrollWidth=360`** (zero horizontal overflow).
- All 3 modal states visually verified via headless Chrome screenshots (`First-Time Admin Setup`, `Logged-In Change Admin Password`, `Post-Setup Locked Notice`).
- Live DB restored after testing so Admin remains in first-time setup state for evaluation.

### 3.4 Secret Scan Across Repository Files
Scanned all `.py`, `.js`, `.html`, `.css`, `.md`, `.json`, `.yml`, `.yaml`, `.ps1`, `.sh`, `.txt`, `.ini`, `.example` files (excluding `.env`, `accessroute.db`, `.coverage`):
- Hardcoded `.env` secret matches (`LEAKS`): **`[]`**
- Private key/keystore files (`*.pem`, `*.key`, `*.pfx`, `*.p12`, `*.kdbx`): **`[]`**

### 3.5 Known Discrepancy / Legacy Test Note (Honest Status)
Running `python -m pytest tests/test_backend_api.py tests/test_phase2.py --tb=line -q` on 2026-12-20 returned **5 errors + 5 failures (`401 != 200`)** because those earlier test fixtures still submit hardcoded legacy demo credentials (e.g., `Admin@123`) rather than reading the generated credentials from `.env` (which now returns `HTTP 401` by design). Similarly, `README.md` still lists those pre-`.env` placeholder credentials; update both files to read credentials from `.env` if running the legacy pytest suites in CI.

---

## 4. Packaging & Reproduction Steps

- **Included files (clean zips):** application source, tests, `Dockerfile`, `docker-compose.yml`, `start.ps1`, `start.sh`, `requirements.txt`, `.env.example`, `EVIDENCE.md`, `PROJECT_DOCUMENT.md`, `README.md`, QR assets.
- **Excluded from all zips:** `.env`, `accessroute.db`, `uploads/*`, `__pycache__/`, `.pytest_cache/`, `.coverage`, `node_modules/`, `venv/`, private keys.
- **To run on a clean machine:**
  1. Copy `.env.example` to `.env` and fill in `ACCESSROUTE_JWT_SECRET`, `ACCESSROUTE_ADMIN_PASSWORD`, `ACCESSROUTE_STAFF_PASSWORD`, and `ACCESSROUTE_MAP_SECURITY_KEY`.
  2. Run `.\start.ps1` (Windows), `./start.sh` (Linux/macOS), or `docker compose up --build -d` (Docker). SQLite initializes and seeds automatically on startup.
  3. Open `http://localhost:8080/index.html`, `http://localhost:8080/user.html`, or `http://localhost:8080/visionroute.html`.
