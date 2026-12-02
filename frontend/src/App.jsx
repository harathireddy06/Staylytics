import React, { useState } from "react";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import ProtectedRoute from "./components/ProtectedRoute";
import { AuthProvider, useAuth } from "./context/AuthContext";
import ComplaintDetailsPage from "./pages/ComplaintDetailsPage";
import ComplaintsPage from "./pages/ComplaintsPage";
import GuestPortalPage from "./pages/GuestPortalPage";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";
import StaffDashboardPage from "./pages/StaffDashboardPage";

function DefaultRedirect() {
  const { user, isAuthenticated } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <Navigate to={user.role === "guest" ? "/guest" : "/dashboard"} replace />;
}

function AppShell({ user, children }) {
  const { logout } = useAuth();
  const [navigationOpen, setNavigationOpen] = useState(false);
  const location = useLocation();
  const guestHome = user.role === "guest" ? "/guest" : "/dashboard";
  const pageTitle =
    location.pathname === "/dashboard"
      ? user.role === "manager"
        ? "Management overview"
        : "My department queue"
      : location.pathname === "/complaints"
        ? "Complaints"
        : location.pathname.startsWith("/complaints/")
          ? "Complaint details"
          : "Guest portal";
  const navigation = user.role === "guest"
    ? [{ to: "/guest", label: "Guest portal", end: true }]
    : user.role === "manager"
      ? [
          { to: "/dashboard", label: "Overview", end: true },
          { to: "/complaints", label: "Complaints" },
        ]
      : [
          { to: "/dashboard", label: "My queue", end: true },
          { to: "/complaints", label: "Department complaints" },
        ];

  const closeNavigation = () => setNavigationOpen(false);

  return (
    <div className="app-shell">
      {navigationOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close navigation"
          onClick={closeNavigation}
        />
      )}
      <aside
        id="app-navigation"
        className={`sidebar${navigationOpen ? " sidebar-open" : ""}`}
        aria-label="Application navigation"
      >
        <Link to={guestHome} className="brand-link sidebar-brand" onClick={closeNavigation}>
          <span className="brand-mark" aria-hidden="true">S</span>
          <span className="brand-copy">
            <strong>StayLytics</strong>
            <small>Guest experience</small>
          </span>
        </Link>
        <div className="sidebar-section-label">Workspace</div>
        <nav className="sidebar-links" aria-label="Main navigation">
          {navigation.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => (isActive ? "active" : "")}
              onClick={closeNavigation}
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-user">
          <span className="user-avatar" aria-hidden="true">
            {(user.full_name || "Guest").trim().charAt(0).toUpperCase()}
          </span>
          <span className="user-details">
            <span className="user-name">{user.full_name}</span>
            <span className="user-role">
              {user.role === "staff" ? user.department || "Staff" : user.role}
            </span>
          </span>
          <button type="button" className="btn-ghost" onClick={logout}>
            Sign out
          </button>
        </div>
      </aside>

      <div className="app-main">
        <header className="app-topbar">
          <button
            type="button"
            className="menu-toggle"
            aria-controls="app-navigation"
            aria-expanded={navigationOpen}
            onClick={() => setNavigationOpen((open) => !open)}
          >
            Menu
          </button>
          <div className="app-page-title">{pageTitle}</div>
          <span className="topbar-role">{user.role}</span>
        </header>
        <div className="route-content">{children}</div>
      </div>
    </div>
  );
}

function AppRoutes() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="page-center">
        <div className="card">Verifying your session...</div>
      </div>
    );
  }

  const routes = (
    <Routes>
      <Route path="/" element={<DefaultRedirect />} />
      <Route path="/login" element={user ? <DefaultRedirect /> : <LoginPage />} />
      <Route path="/register" element={user ? <DefaultRedirect /> : <RegisterPage />} />
      <Route
        path="/guest"
        element={
          <ProtectedRoute allowedRoles={["guest"]}>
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
      <Route
        path="/complaints"
        element={
          <ProtectedRoute allowedRoles={["staff", "manager"]}>
            <ComplaintsPage />
          </ProtectedRoute>
        }
      />
      <Route
        path="/complaints/:complaintId"
        element={
          <ProtectedRoute allowedRoles={["staff", "manager"]}>
            <ComplaintDetailsPage />
          </ProtectedRoute>
        }
      />
      <Route path="*" element={<DefaultRedirect />} />
    </Routes>
  );

  return user ? <AppShell user={user}>{routes}</AppShell> : routes;
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AppRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
