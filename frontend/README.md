# StayLytics HOT-04 Frontend (User-Side Authentication & Portal)

React + Vite frontend implementing user-side authentication (`Login`, `Register`, `AuthContext`, silent JWT refresh, `ProtectedRoute` RBAC) wired directly to the FastAPI backend.

## Run Locally

```bash
cd frontend
npm install
npm run dev
```

Start the backend separately from the repository root:

```bash
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The frontend runs on `http://localhost:5173`. Its `/api` requests are forwarded by Vite to the backend at `http://localhost:8000`. Set `VITE_API_BASE_URL` in `.env` only when using a different API URL.
