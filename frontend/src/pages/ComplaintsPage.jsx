import React, { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

const priorityOrder = { Immediate: 4, High: 3, Elevated: 2, Normal: 1 };

export default function ComplaintsPage() {
  const { user } = useAuth();
  const [complaints, setComplaints] = useState([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [sortBy, setSortBy] = useState("newest");
  const [includeSample, setIncludeSample] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    apiFetch(`/complaints?include_sample=${includeSample}`)
      .then((data) => {
        if (active) setComplaints(data.complaints || []);
      })
      .catch((err) => {
        if (active) setError(err.message || "Unable to load complaints.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [includeSample]);

  const filteredComplaints = useMemo(() => {
    const term = search.trim().toLowerCase();
    const results = complaints.filter((complaint) => {
      const matchesText =
        !term ||
        [
          complaint.complaint_id,
          complaint.description,
          complaint.room_number,
          complaint.guest_name,
          complaint.department,
          complaint.category,
        ]
          .filter(Boolean)
          .some((value) => String(value).toLowerCase().includes(term));
      const matchesStatus = !statusFilter || complaint.status === statusFilter;
      const matchesCategory = !categoryFilter || complaint.category === categoryFilter;
      return matchesText && matchesStatus && matchesCategory;
    });

    return results.sort((left, right) => {
      if (sortBy === "oldest") return (left.created_at || "").localeCompare(right.created_at || "");
      if (sortBy === "priority") {
        return (
          (priorityOrder[right.priority] || 0) - (priorityOrder[left.priority] || 0) ||
          (right.created_at || "").localeCompare(left.created_at || "")
        );
      }
      return (right.created_at || "").localeCompare(left.created_at || "");
    });
  }, [complaints, search, statusFilter, categoryFilter, sortBy]);

  return (
    <main className="container">
      <header className="page-header">
        <div>
          <span className="eyebrow">{user.role === "manager" ? "Management" : user.department || "Staff"}</span>
          <h1>Complaints</h1>
          <p className="muted">
            {user.role === "manager"
              ? "Search and review complaints across all departments."
              : "Search and review complaints assigned to your department."}
          </p>
        </div>
        {user.role === "manager" && (
          <label className="checkbox-label sample-toggle">
            <input
              type="checkbox"
              checked={includeSample}
              onChange={(event) => setIncludeSample(event.target.checked)}
            />
            Include sample cases
          </label>
        )}
      </header>

      {error && <div className="alert-error" role="alert">{error}</div>}

      <section className="card">
        <div className="filter-grid">
          <label>
            Search
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="ID, room, guest, or description"
            />
          </label>
          <label>
            Status
            <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}>
              <option value="">All statuses</option>
              {["Submitted", "Assigned", "In Progress", "Resolved", "Closed"].map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
          </label>
          <label>
            Category
            <select value={categoryFilter} onChange={(event) => setCategoryFilter(event.target.value)}>
              <option value="">All categories</option>
              {[
                "Housekeeping",
                "Maintenance",
                "Food and Beverage",
                "Front Office",
                "Staff Behavior",
                "Room Service",
                "Security",
                "Other",
              ].map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
          </label>
          <label>
            Sort by
            <select value={sortBy} onChange={(event) => setSortBy(event.target.value)}>
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
              <option value="priority">Priority</option>
            </select>
          </label>
        </div>
        <div className="list-summary">
          <span className="muted small">
            Showing {filteredComplaints.length} of {complaints.length} complaints
          </span>
        </div>

        {loading ? (
          <div className="loading-state">Loading complaints...</div>
        ) : filteredComplaints.length ? (
          <div className="complaint-list">
            {filteredComplaints.map((complaint) => (
              <article className="complaint-row" key={complaint.complaint_id}>
                <div className="complaint-row-main">
                  <div className="row-between">
                    <div className="complaint-title">
                      <strong>{complaint.category} · Room {complaint.room_number}</strong>
                      <span className="muted small">
                        {complaint.complaint_id}
                        {complaint.is_sample_data && <span className="sample-label">Sample</span>}
                      </span>
                    </div>
                    <span
                      className="pill status-pill"
                      data-status={(complaint.status || "").toLowerCase()}
                    >
                      {complaint.status}
                    </span>
                  </div>
                  <p>{complaint.description}</p>
                  <div className="inline-meta">
                    <span>{complaint.department}</span>
                    <span>{complaint.priority || complaint.urgency} priority</span>
                    <span>{complaint.created_at ? new Date(complaint.created_at).toLocaleString() : "Date unavailable"}</span>
                  </div>
                </div>
                <Link className="btn-secondary" to={`/complaints/${complaint.complaint_id}`}>
                  Open details
                </Link>
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">
            <strong>No matching complaints</strong>
            Try changing your search or filters.
          </div>
        )}
      </section>
    </main>
  );
}
