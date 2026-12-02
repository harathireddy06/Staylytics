# StayLytics HOT-04 Frontend (User-Side Authentication & Portal)

React + Vite frontend implementing user-side authentication (`Login`, `Register`, `AuthContext`, silent JWT refresh, `ProtectedRoute` RBAC) wired directly to the FastAPI backend.

## Run Locally

```bash
cd Staylytics/frontend
npm install
npm run dev
```

Frontend runs on `http://localhost:5173` and connects to `http://localhost:8000` (override with `VITE_API_BASE_URL` in `.env`).
