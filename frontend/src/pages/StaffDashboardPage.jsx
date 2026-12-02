import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

function StaffQueue() {
  const { user } = useAuth();
  const [complaints, setComplaints] = useState([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const loadQueue = useCallback(async () => {
    setError("");
    setRefreshing(true);
    try {
      const data = await apiFetch("/complaints?include_sample=false");
      setComplaints(data.complaints || []);
    } catch (err) {
      setError(err.message || "Unable to load your department queue.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadQueue();
  }, [loadQueue]);

  const active = complaints.filter(
    (complaint) => !["Resolved", "Closed"].includes(complaint.status)
  );
  const highPriority = active.filter(
    (complaint) => ["High", "Critical"].includes(complaint.urgency) ||
      ["High", "Immediate"].includes(complaint.priority)
  );

  return (
    <main className="container">
      <header className="page-header">
        <div>
          <span className="eyebrow">{user.department || "Staff workspace"}</span>
          <h1>My department queue</h1>
          <p className="muted">Work on complaints assigned to your department.</p>
        </div>
        <div className="header-actions">
          <button type="button" className="btn-ghost" onClick={loadQueue} disabled={refreshing}>
            {refreshing ? "Refreshing..." : "Refresh"}
          </button>
          <Link to="/complaints" className="btn-primary">View all complaints</Link>
        </div>
      </header>

      {error && <div className="alert-error" role="alert">{error}</div>}
      <div className="kpi-grid">
        <div className="card kpi-card">
          <span className="kpi-label">Open complaints</span>
          <strong className="kpi-value">{active.length}</strong>
          <span className="kpi-note">Assigned to your department</span>
        </div>
        <div className="card kpi-card">
          <span className="kpi-label">High priority</span>
          <strong className="kpi-value">{highPriority.length}</strong>
          <span className="kpi-note">Needs attention</span>
        </div>
        <div className="card kpi-card">
          <span className="kpi-label">Resolved</span>
          <strong className="kpi-value">
            {complaints.filter((item) => ["Resolved", "Closed"].includes(item.status)).length}
          </strong>
          <span className="kpi-note">Completed cases</span>
        </div>
        <div className="card kpi-card">
          <span className="kpi-label">Department</span>
          <strong className="kpi-value kpi-department">{user.department || "Not set"}</strong>
          <span className="kpi-note">Access is limited to this team</span>
        </div>
      </div>

      <section className="card queue-panel">
        <div className="panel-heading">
          <div>
            <h2>Open work</h2>
            <p className="muted small">Recently submitted complaints, newest first.</p>
          </div>
          <span className="pill">{active.length} open</span>
        </div>
        {loading ? (
          <div className="loading-state">Loading your queue...</div>
        ) : active.length ? (
          <div className="complaint-list">
            {active.slice(0, 8).map((complaint) => (
              <article className="complaint-row" key={complaint.complaint_id}>
                <div className="complaint-row-main">
                  <div className="row-between">
                    <div className="complaint-title">
                      <strong>{complaint.category} · Room {complaint.room_number}</strong>
                      <span className="muted small">{complaint.complaint_id}</span>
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
                    <span>{complaint.urgency} urgency</span>
                    <span>{complaint.created_at ? new Date(complaint.created_at).toLocaleString() : ""}</span>
                  </div>
                </div>
                <Link className="btn-secondary" to={`/complaints/${complaint.complaint_id}`}>
                  Review
                </Link>
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">
            <strong>Your queue is clear</strong>
            New complaints assigned to your department will appear here.
          </div>
        )}
      </section>
    </main>
  );
}

function ManagerOverview() {
  const [summary, setSummary] = useState(null);
  const [dna, setDna] = useState(null);
  const [rootCauses, setRootCauses] = useState(null);
  const [recoveries, setRecoveries] = useState([]);
  const [recoverySelection, setRecoverySelection] = useState({});
  const [recoveryBusy, setRecoveryBusy] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const loadManagementData = useCallback(async () => {
    setError("");
    setLoading(true);
    try {
      const [summaryData, dnaData, causeData, recoveryData] = await Promise.all([
        apiFetch("/dashboard/summary?include_sample=false"),
        apiFetch("/dna/patterns?include_sample=false"),
        apiFetch("/root-cause/analyze?include_sample=false&use_ai_refinement=false"),
        apiFetch("/recovery/actions"),
      ]);
      setSummary(summaryData);
      setDna(dnaData);
      setRootCauses(causeData);
      setRecoveries(recoveryData.recovery_actions || []);
    } catch (err) {
      setError(err.message || "Unable to load management insights.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadManagementData();
  }, [loadManagementData]);

  const pendingRecoveries = recoveries.filter(
    (item) => item.approval_status === "Pending Management Approval"
  );

  const decideRecovery = async (recovery, decision) => {
    setError("");
    setRecoveryBusy(recovery.recovery_id);
    try {
      if (decision === "approve") {
        const selectedOptionId =
          recoverySelection[recovery.recovery_id] || recovery.recommended_option_id;
        await apiFetch("/recovery/approve", {
          method: "POST",
          body: JSON.stringify({
            recovery_id: recovery.recovery_id,
            selected_option_id: selectedOptionId,
            approved_by: "Management",
          }),
        });
      } else {
        await apiFetch("/recovery/reject", {
          method: "POST",
          body: JSON.stringify({ recovery_id: recovery.recovery_id }),
        });
      }
      await loadManagementData();
    } catch (err) {
      setError(err.message || "Unable to update the recovery decision.");
    } finally {
      setRecoveryBusy("");
    }
  };

  return (
    <main className="container">
      <header className="page-header">
        <div>
          <span className="eyebrow">Management</span>
          <h1>Service overview</h1>
          <p className="muted">Organization-wide service trends and decisions.</p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="btn-ghost"
            onClick={loadManagementData}
            disabled={loading}
          >
            {loading ? "Refreshing..." : "Refresh"}
          </button>
          <Link to="/complaints" className="btn-primary">Manage complaints</Link>
        </div>
      </header>

      {error && <div className="alert-error" role="alert">{error}</div>}
      {loading && !summary && <div className="loading-state">Loading management overview...</div>}

      {summary && (
        <div className="kpi-grid">
          <div className="card kpi-card">
            <span className="kpi-label">Real complaints</span>
            <strong className="kpi-value">{summary.total_complaints}</strong>
            <span className="kpi-note">Sample cases excluded</span>
          </div>
          <div className="card kpi-card">
            <span className="kpi-label">Pending</span>
            <strong className="kpi-value">{summary.pending_complaints}</strong>
            <span className="kpi-note">Awaiting resolution</span>
          </div>
          <div className="card kpi-card">
            <span className="kpi-label">High priority</span>
            <strong className="kpi-value">{summary.high_priority_complaints}</strong>
            <span className="kpi-note">Needs attention</span>
          </div>
          <div className="card kpi-card">
            <span className="kpi-label">Pending approvals</span>
            <strong className="kpi-value">{pendingRecoveries.length}</strong>
            <span className="kpi-note">Service recovery decisions</span>
          </div>
        </div>
      )}

      <div className="dashboard-grid">
        <section className="card">
          <div className="panel-heading">
            <div>
              <h2>Recurring patterns</h2>
              <p className="muted small">Complaint DNA · {dna?.cluster_count ?? 0} groups</p>
            </div>
          </div>
          {dna?.clusters?.length ? (
            <div className="list-stack">
              {dna.clusters.slice(0, 5).map((cluster) => (
                <article className="list-item" key={cluster.dna_id}>
                  <div className="row-between">
                    <strong>{cluster.pattern_title}</strong>
                    <span className="pill">{cluster.complaint_count} cases</span>
                  </div>
                  <p className="muted small">
                    Rooms: {(cluster.affected_rooms || []).join(", ") || "Not recorded"}
                  </p>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">No recurring patterns were identified.</div>
          )}
        </section>

        <section className="card">
          <div className="panel-heading">
            <div>
              <h2>Root-cause overview</h2>
              <p className="muted small">{rootCauses?.hypothesis_count ?? 0} organization-wide hypotheses</p>
            </div>
          </div>
          {rootCauses?.disclaimer && <p className="muted small">{rootCauses.disclaimer}</p>}
          {rootCauses?.hypotheses?.length ? (
            <div className="list-stack">
              {rootCauses.hypotheses.slice(0, 5).map((hypothesis) => (
                <article className="list-item" key={hypothesis.hypothesis_id}>
                  <div className="row-between">
                    <strong>{hypothesis.possible_root_cause}</strong>
                    <span className="pill">{hypothesis.confidence_level} confidence</span>
                  </div>
                  <p className="muted small">{hypothesis.evidence_summary}</p>
                </article>
              ))}
            </div>
          ) : (
            <div className="empty-state">No organization-wide insights to show yet.</div>
          )}
        </section>
      </div>

      <section className="card queue-panel">
        <div className="panel-heading">
          <div>
            <h2>Service recovery approvals</h2>
            <p className="muted small">Open a complaint to approve or reject a pending simulation.</p>
          </div>
          <span className="pill">{pendingRecoveries.length} pending</span>
        </div>
        {pendingRecoveries.length ? (
          <div className="list-stack">
            {pendingRecoveries.slice(0, 6).map((recovery) => (
              <article className="list-item row-between" key={recovery.recovery_id}>
                <div>
                  <strong>{recovery.recovery_id}</strong>
                  <p className="muted small">{recovery.complaint_summary}</p>
                  {recovery.estimate_disclaimer && (
                    <p className="muted small">{recovery.estimate_disclaimer}</p>
                  )}
                </div>
                {recovery.complaint_id ? (
                  <Link className="btn-secondary" to={`/complaints/${recovery.complaint_id}`}>
                    Review options
                  </Link>
                ) : (
                  <div className="recovery-quick-actions">
                    <span className="muted small">Legacy simulation · no complaint linked</span>
                    <select
                      aria-label={`Recovery option for ${recovery.recovery_id}`}
                      value={
                        recoverySelection[recovery.recovery_id] ||
                        recovery.recommended_option_id ||
                        ""
                      }
                      onChange={(event) =>
                        setRecoverySelection((current) => ({
                          ...current,
                          [recovery.recovery_id]: event.target.value,
                        }))
                      }
                    >
                      {(recovery.options || []).map((option) => (
                        <option key={option.option_id} value={option.option_id}>
                          {option.title}
                        </option>
                      ))}
                    </select>
                    <div className="header-actions">
                      <button
                        type="button"
                        className="btn-secondary"
                        onClick={() => decideRecovery(recovery, "approve")}
                        disabled={Boolean(recoveryBusy)}
                      >
                        {recoveryBusy === recovery.recovery_id ? "Saving..." : "Approve"}
                      </button>
                      <button
                        type="button"
                        className="btn-ghost"
                        onClick={() => decideRecovery(recovery, "reject")}
                        disabled={Boolean(recoveryBusy)}
                      >
                        Reject
                      </button>
                    </div>
                  </div>
                )}
              </article>
            ))}
          </div>
        ) : (
          <div className="empty-state">There are no recovery decisions awaiting approval.</div>
        )}
      </section>
    </main>
  );
}

export default function StaffDashboardPage() {
  const { user } = useAuth();
  return user.role === "manager" ? <ManagerOverview /> : <StaffQueue />;
}
