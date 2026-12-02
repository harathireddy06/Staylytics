# HOT-04: Guest Complaint Root-Cause Intelligence (Backend)

FastAPI backend for guest complaint intake, AI classification, automatic department routing, semantic Complaint DNA pattern detection, evidence-based root-cause hypothesis generation, AI service recovery simulation, and executive dashboard analytics — persisted entirely in local JSON files.

## Features

1. **Guest Complaint Portal API** (`POST /complaints`, `POST /complaints/upload-image`, `POST /complaints/submit-with-image`)
2. **AI Complaint Classification** (`app/ai/complaint_classifier.py`) with Gemini / OpenAI support and deterministic rule-based fallback
3. **Automatic Department Assignment** (`app/services/assignment_service.py`) with urgency-aware SLA & priority escalation
4. **Complaint Lifecycle Tracking** (`GET /complaints`, `GET /complaints/{id}`, `GET /complaints/{id}/track`, `PATCH /complaints/{id}/status`)
5. **Complaint DNA – Hidden Pattern Detection** (`app/ai/complaint_embeddings.py`, `app/ai/complaint_clustering.py`) using `all-MiniLM-L6-v2` embeddings, cosine similarity, and `DBSCAN` clustering with local embedding caching
6. **Root-Cause Intelligence** (`app/ai/root_cause_engine.py`) generating unconfirmed, evidence-backed hypotheses
7. **AI Service Recovery Simulator** (`POST /recovery/simulate`, `POST /recovery/approve`) with rule-based scoring and mandatory management approval
8. **Management Dashboard APIs** (`GET /dashboard/summary`, `GET /dashboard/department-performance`, `GET /dashboard/trends`)
9. **Safe Local JSON Storage** (`app/storage/storage_service.py`) using absolute project paths, `filelock`, and atomic temp-file replacement (zero external databases)

## Setup Instructions

```bash
cd Staylytics/backend
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

Configure `.env` (see `.env.example`):

```env
AI_PROVIDER=gemini
GEMINI_API_KEY=your_gemini_api_key_here
```

> If no API key is configured, the backend automatically uses its built-in rule-based fallback classifier and template engine so all endpoints remain fully operational.

## Running the Backend

```bash
cd Staylytics/backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive API documentation is available at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Running Tests

```bash
cd Staylytics/backend
.\.venv\Scripts\pytest.exe -v
```

## Key API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Health status, active AI mode, and storage count |
| `POST` | `/auth/register` | Register a guest account (or staff/manager with invite code) |
| `POST` | `/auth/login` | Authenticate and issue JWT access + refresh tokens & HttpOnly cookies |
| `POST` | `/auth/refresh` | Rotate refresh token against server-side session store |
| `POST` | `/auth/logout` | Revoke active server-side session and clear auth cookies |
| `GET` | `/auth/me` | Return verified current user profile |
| `GET` | `/auth/users` | List registered users (Manager only) |
| `POST` | `/complaints` | Submit a guest complaint (AI classify + assign + save) |
| `POST` | `/complaints/upload-image` | Upload & validate complaint photo |
| `POST` | `/complaints/submit-with-image` | Submit complaint + photo via `multipart/form-data` |
| `GET` | `/complaints` | List complaints with optional filters |
| `GET` | `/complaints/{complaint_id}` | Get complaint details |
| `GET` | `/complaints/{complaint_id}/track` | Get status timeline & SLA info |
| `PATCH` | `/complaints/{complaint_id}/status` | Update status with transition validation |
| `PATCH` | `/complaints/{complaint_id}/assign` | Manually reassign department or priority |
| `GET` | `/departments` | List configured hotel departments |
| `GET` | `/dna/patterns` | Detect Complaint DNA clusters & patterns |
| `GET` | `/dna/similar/{complaint_id}` | Find semantically similar complaints |
| `GET` | `/root-cause/analyze` | Generate evidence-backed root-cause hypotheses |
| `POST` | `/recovery/simulate` | Simulate & score service recovery options |
| `POST` | `/recovery/approve` | Approve a recovery option (management gate) |
| `GET` | `/recovery/actions` | List simulated/approved recovery actions |
| `GET` | `/dashboard/summary` | Executive KPIs, counts, top patterns, recovery stats |
| `GET` | `/dashboard/department-performance` | Department resolution & SLA statistics |
| `GET` | `/dashboard/trends` | Complaint trends (`day`, `week`, or `month`) |
