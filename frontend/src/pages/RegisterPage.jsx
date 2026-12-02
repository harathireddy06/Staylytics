import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    confirmPassword: "",
    role: "guest",
    room_number: "",
    department: "",
    invite_code: "",
  });
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const updateField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (form.full_name.trim().length < 2) {
      setError("Full name must be at least 2 characters.");
      return;
    }
    if (form.password.length < 8 || !/[a-zA-Z]/.test(form.password) || !/\d/.test(form.password)) {
      setError("Password must be at least 8 characters and include both letters and numbers.");
      return;
    }
    if (form.password !== form.confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (form.role !== "guest" && !form.invite_code.trim()) {
      setError(`An invite code is required to register as ${form.role}.`);
      return;
    }

    setSubmitting(true);
    try {
      const createdUser = await register({
        full_name: form.full_name.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role,
        room_number: form.role === "guest" ? form.room_number.trim() || null : null,
        department: form.role !== "guest" ? form.department.trim() || null : null,
        invite_code: form.role !== "guest" ? form.invite_code.trim() : null,
      });
      navigate(createdUser.role === "guest" ? "/guest" : "/dashboard", { replace: true });
    } catch (err) {
      setError(err.message || "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="page-center">
      <div className="card auth-card">
        <div className="brand-badge">StayLytics · Guest experience</div>
        <h1>Create your account</h1>
        <p className="muted">Guests can sign up directly. Staff and managers need an invite code.</p>

        {error && <div className="alert-error">{error}</div>}

        <form onSubmit={handleSubmit} className="form-stack">
          <label>
            Full Name
            <input
              type="text"
              value={form.full_name}
              onChange={(e) => updateField("full_name", e.target.value)}
              placeholder="Aarav Mehta"
              required
            />
          </label>

          <label>
            Email
            <input
              type="email"
              value={form.email}
              onChange={(e) => updateField("email", e.target.value)}
              placeholder="guest@example.com"
              required
            />
          </label>

          <label>
            Account Role
            <select value={form.role} onChange={(e) => updateField("role", e.target.value)}>
              <option value="guest">Hotel Guest</option>
              <option value="staff">Hotel Staff (Invite Code)</option>
              <option value="manager">Hotel Manager (Invite Code)</option>
            </select>
          </label>

          {form.role === "guest" ? (
            <label>
              Room Number (optional)
              <input
                type="text"
                value={form.room_number}
                onChange={(e) => updateField("room_number", e.target.value)}
                placeholder="e.g. 305"
              />
            </label>
          ) : (
            <>
              <label>
                Department
                <input
                  type="text"
                  value={form.department}
                  onChange={(e) => updateField("department", e.target.value)}
                  placeholder="e.g. Maintenance Department"
                  required={form.role === "staff"}
                />
              </label>
              <label>
                Invite Code
                <input
                  type="text"
                  value={form.invite_code}
                  onChange={(e) => updateField("invite_code", e.target.value)}
                  placeholder="Enter staff/manager invite code"
                  required
                />
              </label>
            </>
          )}

          <label>
            Password
            <input
              type="password"
              value={form.password}
              onChange={(e) => updateField("password", e.target.value)}
              placeholder="Min 8 chars, letters + numbers"
              required
            />
          </label>

          <label>
            Confirm Password
            <input
              type="password"
              value={form.confirmPassword}
              onChange={(e) => updateField("confirmPassword", e.target.value)}
              placeholder="Re-enter password"
              required
            />
          </label>

          <button type="submit" className="btn-primary" disabled={submitting}>
            {submitting ? "Creating account..." : "Create Account"}
          </button>
        </form>

        <p className="footer-link">
          Already registered? <Link to="/login">Sign in</Link>
        </p>
      </div>
    </div>
  );
}
