import React from "react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import { AuthProvider, useAuth } from "./context/AuthContext";
import GuestPortalPage from "./pages/GuestPortalPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import StaffDashboardPage from "./pages/StaffDashboardPage";

function Navbar() {
  const { user, isAuthenticated, logout } = useAuth();
  if (!isAuthenticated) return null;

  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="topbar-left">
          <span className="brand-badge">HOT-04 · StayLytics</span>
          <nav className="nav-links">
            <Link to="/guest">Guest Portal</Link>
            {(user.role === "staff" || user.role === "manager") && (
              <Link to="/dashboard">Intelligence Dashboard</Link>
            )}
          </nav>
        </div>
        <div className="topbar-right">
          <span className="muted small">
            {user.full_name} ({user.role})
          </span>
          <button type="button" className="btn-ghost" onClick={logout}>
            Sign Out
          </button>
        </div>
      </div>
    </header>
  );
}

function DefaultRedirect() {
  const { user, isAuthenticated, loading } = useAuth();
  if (loading) return null;
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "guest" ? "/guest" : "/dashboard"} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Navbar />
        <Routes>
          <Route path="/" element={<DefaultRedirect />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route
            path="/guest"
            element={
              <ProtectedRoute allowedRoles={["guest", "staff", "manager"]}>
                <GuestPortalPage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/dashboard"
            element={
              <ProtectedRoute allowedRoles={["staff", "manager"]}>
                <StaffDashboardPage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<DefaultRedirect />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}
