# StayLytics

The canonical application is organized into one backend and one frontend:

- `backend/` — FastAPI API and local JSON storage
- `frontend/` — React application served by Vite

Run the backend and frontend in separate PowerShell terminals from the repository root.

## Backend

```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Frontend

```powershell
Set-Location frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite forwards frontend `/api` requests to the backend on port 8000. The backend health endpoint and API docs are available at `http://localhost:8000/health` and `http://localhost:8000/docs`.
