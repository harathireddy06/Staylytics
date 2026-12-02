import React, { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const redirectUser = (loggedInUser) => {
    const from = location.state?.from?.pathname;
    if (from) {
      navigate(from, { replace: true });
      return;
    }
    navigate(loggedInUser.role === "guest" ? "/guest" : "/dashboard", { replace: true });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    if (!email.trim() || !password) {
      setError("Please enter both email and password.");
      return;
    }
    setSubmitting(true);
    try {
      const loggedInUser = await login(email.trim(), password);
      redirectUser(loggedInUser);
    } catch (err) {
      setError(err.message || "Unable to sign in.");
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = (demoEmail, demoPassword) => {
    setEmail(demoEmail);
    setPassword(demoPassword);
    setError("");
  };

  return (
    <div className="page-center">
      <div className="card auth-card">
        <div className="brand-badge">HOT-04 · StayLytics</div>
        <h1>Sign In</h1>
        <p className="muted">Access the Guest Complaint Portal or Management Intelligence Dashboard.</p>

        {error && <div className="alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="form-stack">
          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@hotel.com"
              autoComplete="email"
              required
            />
          </label>

          <label>
            Password
            <div className="password-row">
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter password"
                autoComplete="current-password"
                required
              />
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setShowPassword((prev) => !prev)}
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
          </label>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Signing in..." : "Sign In"}
          </button>
        </form>

        <div className="demo-box">
          <div className="demo-title">Hackathon Demo Accounts</div>
          <div className="demo-actions">
            <button
              type="button"
              className="btn-chip"
              onClick={() => fillDemo("guest@staylytics.demo", "GuestPass123")}
            >
              Demo Guest
            </button>
            <button
              type="button"
              className="btn-chip"
              onClick={() => fillDemo("staff@staylytics.demo", "StaffPass123")}
            >
              Demo Staff
            </button>
            <button
              type="button"
              className="btn-chip"
              onClick={() => fillDemo("manager@staylytics.demo", "ManagerPass123")}
            >
              Demo Manager
            </button>
          </div>
        </div>

        <p className="footer-link">
          New guest or staff member? <Link to="/register">Create an account</Link>
        </p>
      </div>
    </div>
  );
}
