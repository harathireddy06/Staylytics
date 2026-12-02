import React from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({ children, allowedRoles }) {
  const { user, loading, isAuthenticated } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="page-center">
        <div className="card">Verifying your session...</div>
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <div className="page-center">
        <div className="card auth-card">
          <h2>Access Denied (403)</h2>
          <p className="muted">
            Your account role (<strong>{user.role}</strong>) does not have permission to view this page.
          </p>
        </div>
      </div>
    );
  }

  return children;
}
