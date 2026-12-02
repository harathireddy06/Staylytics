import React, { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

function ComplaintReference({ complaintId }) {
  return (
    <Link to={`/complaints/${complaintId}`} className="reference-link">
      {complaintId}
    </Link>
  );
}

function AnalysisPanel({
  title,
  description,
  data,
  error,
  loading,
  onRetry,
  children,
}) {
  return (
    <section className="card analysis-panel">
      <div className="panel-heading">
        <div>
          <h2>{title}</h2>
          <p className="muted small">{description}</p>
        </div>
        {data && <span className="pill">{data.analysis_provider}</span>}
      </div>
      {loading ? (
        <div className="loading-state">Generating complaint-specific analysis...</div>
      ) : error ? (
        <div className="analysis-error" role="alert">
          <p>{error}</p>
          <button type="button" className="btn-secondary" onClick={onRetry}>
            Retry analysis
          </button>
        </div>
      ) : data ? (
        children
      ) : (
        <div className="empty-state">Analysis is not available yet.</div>
      )}
    </section>
  );
}

export default function ComplaintDetailsPage() {
  const { complaintId } = useParams();
  const { user } = useAuth();
  const navigate = useNavigate();
  const [complaint, setComplaint] = useState(null);
  const [tracking, setTracking] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [rootCause, setRootCause] = useState(null);
  const [rootCauseError, setRootCauseError] = useState("");
  const [rootCauseLoading, setRootCauseLoading] = useState(false);
  const [recommendations, setRecommendations] = useState(null);
  const [recommendationsError, setRecommendationsError] = useState("");
  const [recommendationsLoading, setRecommendationsLoading] = useState(false);
  const [nextStatus, setNextStatus] = useState("");
  const [statusNotes, setStatusNotes] = useState("");
  const [updatingStatus, setUpdatingStatus] = useState(false);
  const [notice, setNotice] = useState("");
  const [recoveryActions, setRecoveryActions] = useState([]);
  const [recoveryError, setRecoveryError] = useState("");
  const [creatingSimulation, setCreatingSimulation] = useState(false);
  const [recoveryBusy, setRecoveryBusy] = useState("");
  const [deleting, setDeleting] = useState(false);

  const loadDetails = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [complaintData, trackingData] = await Promise.all([
        apiFetch(`/complaints/${complaintId}`),
        apiFetch(`/complaints/${complaintId}/track`),
      ]);
      setComplaint(complaintData);
      setTracking(trackingData);
      setNextStatus(trackingData.allowed_next_statuses?.[0] || "");
    } catch (err) {
      setError(err.message || "Unable to load complaint details.");
    } finally {
      setLoading(false);
    }
  }, [complaintId]);

  const loadRootCause = useCallback(async () => {
    setRootCauseLoading(true);
    setRootCauseError("");
    try {
      setRootCause(await apiFetch(`/complaints/${complaintId}/root-cause`));
    } catch (err) {
      setRootCauseError(err.message || "Root-cause analysis is unavailable.");
    } finally {
      setRootCauseLoading(false);
    }
  }, [complaintId]);

  const loadRecommendations = useCallback(async () => {
    setRecommendationsLoading(true);
    setRecommendationsError("");
    try {
      setRecommendations(
        await apiFetch(`/complaints/${complaintId}/recommendations`)
      );
    } catch (err) {
      setRecommendationsError(err.message || "Recommendations are unavailable.");
    } finally {
      setRecommendationsLoading(false);
    }
  }, [complaintId]);

  const loadRecoveryActions = useCallback(async () => {
    if (user.role !== "manager") return;
    setRecoveryError("");
    try {
      const data = await apiFetch(
        `/recovery/actions?complaint_id=${encodeURIComponent(complaintId)}`
      );
      setRecoveryActions(data.recovery_actions || []);
    } catch (err) {
      setRecoveryError(err.message || "Unable to load recovery actions.");
    }
  }, [complaintId, user.role]);

  useEffect(() => {
    loadDetails();
    loadRootCause();
    loadRecommendations();
    loadRecoveryActions();
  }, [loadDetails, loadRootCause, loadRecommendations, loadRecoveryActions]);

  const updateStatus = async (event) => {
    event.preventDefault();
    if (!nextStatus) return;
    setError("");
    setNotice("");
    setUpdatingStatus(true);
    try {
      await apiFetch(`/complaints/${complaintId}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus, notes: statusNotes || null }),
      });
      setNotice(`Complaint status updated to ${nextStatus}.`);
      setStatusNotes("");
      await loadDetails();
    } catch (err) {
      setError(err.message || "Unable to update complaint status.");
    } finally {
      setUpdatingStatus(false);
    }
  };

  const createRecoverySimulation = async () => {
    setRecoveryError("");
    setCreatingSimulation(true);
    try {
      await apiFetch("/recovery/simulate", {
        method: "POST",
        body: JSON.stringify({ complaint_id: complaintId }),
      });
      setNotice("Rule-based sample recovery options are ready for review.");
      await loadRecoveryActions();
    } catch (err) {
      setRecoveryError(err.message || "Unable to create the recovery simulation.");
    } finally {
      setCreatingSimulation(false);
    }
  };

  const approveRecovery = async (recovery, option) => {
    setRecoveryError("");
    setRecoveryBusy(`${recovery.recovery_id}:${option.option_id}`);
    try {
      await apiFetch("/recovery/approve", {
        method: "POST",
        body: JSON.stringify({
          recovery_id: recovery.recovery_id,
          selected_option_id: option.option_id,
          approved_by: user.full_name,
        }),
      });
      setNotice("Recovery option approved.");
      await loadRecoveryActions();
    } catch (err) {
      setRecoveryError(err.message || "Unable to approve this recovery option.");
    } finally {
      setRecoveryBusy("");
    }
  };

  const rejectRecovery = async (recovery) => {
    setRecoveryError("");
    setRecoveryBusy(recovery.recovery_id);
    try {
      await apiFetch("/recovery/reject", {
        method: "POST",
        body: JSON.stringify({ recovery_id: recovery.recovery_id }),
      });
      setNotice("Recovery simulation rejected.");
      await loadRecoveryActions();
    } catch (err) {
      setRecoveryError(err.message || "Unable to reject this recovery simulation.");
    } finally {
      setRecoveryBusy("");
    }
  };

  const deleteComplaint = async () => {
    if (!window.confirm(
      `Permanently delete ${complaintId}? This is allowed only for resolved or closed complaints.`
    )) return;
    setDeleting(true);
    setError("");
    try {
      await apiFetch(`/complaints/${complaintId}`, { method: "DELETE" });
      navigate("/complaints", { replace: true });
    } catch (err) {
      setError(err.message || "Unable to delete complaint.");
      setDeleting(false);
    }
  };

  if (loading) {
    return <main className="container"><div className="loading-state">Loading complaint...</div></main>;
  }
  if (error && !complaint) {
    return (
      <main className="container">
        <div className="alert-error" role="alert">{error}</div>
        <Link className="btn-secondary" to="/complaints">Back to complaints</Link>
      </main>
    );
  }
  if (!complaint) return null;

  const isManager = user.role === "manager";
  const canDelete = isManager && ["Resolved", "Closed"].includes(complaint.status);
  const imagePath = complaint.image_path
    ? `/api/${String(complaint.image_path).replace(/^\/+/, "")}`
    : null;

  return (
    <main className="container">
      <header className="page-header">
        <div>
          <Link to="/complaints" className="back-link">Back to complaints</Link>
          <span className="eyebrow">{complaint.department}</span>
          <h1>{complaint.category} · Room {complaint.room_number}</h1>
          <p className="muted">{complaint.complaint_id} · Submitted by {complaint.guest_name || "Guest"}</p>
        </div>
        <span className="pill status-pill" data-status={(complaint.status || "").toLowerCase()}>
          {complaint.status}
        </span>
      </header>

      {error && <div className="alert-error" role="alert">{error}</div>}
      {notice && <div className="alert-success" role="status">{notice}</div>}

      <div className="details-grid">
        <section className="card complaint-overview">
          <div className="panel-heading">
            <div>
              <h2>Complaint</h2>
              <p className="muted small">Urgency: {complaint.urgency} · Priority: {complaint.priority}</p>
            </div>
            {complaint.is_sample_data && <span className="sample-label">Sample case</span>}
          </div>
          <p className="complaint-description">{complaint.description}</p>
          <div className="detail-meta">
            <span><strong>Department</strong>{complaint.department}</span>
            <span><strong>Category</strong>{complaint.category}{complaint.subcategory ? ` · ${complaint.subcategory}` : ""}</span>
            <span><strong>Created</strong>{complaint.created_at ? new Date(complaint.created_at).toLocaleString() : "Unavailable"}</span>
            <span><strong>Last updated</strong>{complaint.updated_at ? new Date(complaint.updated_at).toLocaleString() : "Unavailable"}</span>
            {complaint.resolved_at && (
              <span><strong>Resolved</strong>{new Date(complaint.resolved_at).toLocaleString()}</span>
            )}
          </div>
          {imagePath && (
            <a className="attachment-link" href={imagePath} target="_blank" rel="noreferrer">
              View guest attachment
            </a>
          )}
        </section>

        <section className="card">
          <div className="panel-heading">
            <div>
              <h2>Resolution workflow</h2>
              <p className="muted small">Update status and keep an audit trail.</p>
            </div>
          </div>
          {tracking?.allowed_next_statuses?.length ? (
            <form className="form-stack status-form" onSubmit={updateStatus}>
              <label>
                Next status
                <select value={nextStatus} onChange={(event) => setNextStatus(event.target.value)}>
                  {tracking.allowed_next_statuses.map((status) => (
                    <option key={status} value={status}>{status}</option>
                  ))}
                </select>
              </label>
              <label>
                Update notes
                <textarea
                  rows={3}
                  maxLength={500}
                  value={statusNotes}
                  onChange={(event) => setStatusNotes(event.target.value)}
                  placeholder="What changed or was done?"
                />
              </label>
              <button type="submit" className="btn-primary" disabled={updatingStatus}>
                {updatingStatus ? "Updating..." : "Update status"}
              </button>
            </form>
          ) : (
            <div className="empty-state">This complaint has no available status transitions.</div>
          )}
          {canDelete && (
            <button type="button" className="btn-danger" onClick={deleteComplaint} disabled={deleting}>
              {deleting ? "Deleting..." : "Delete resolved complaint"}
            </button>
          )}
        </section>

        <section className="card timeline-card">
          <div className="panel-heading">
            <div>
              <h2>Status timeline</h2>
              <p className="muted small">
                SLA {tracking?.sla_hours ?? "—"} hours
                {tracking?.sla_breached && <span className="sla-warning"> · SLA breached</span>}
              </p>
            </div>
          </div>
          <ol className="timeline">
            {(tracking?.status_history || []).map((item, index) => (
              <li key={`${item.timestamp}-${index}`}>
                <span className="timeline-dot" />
                <div>
                  <div className="row-between">
                    <strong>{item.status}</strong>
                    <time>{item.timestamp ? new Date(item.timestamp).toLocaleString() : ""}</time>
                  </div>
                  <p className="muted small">Updated by {item.updated_by || "System"}</p>
                  {item.notes && <p className="timeline-note">{item.notes}</p>}
                </div>
              </li>
            ))}
          </ol>
        </section>

        <AnalysisPanel
          title="Root-cause analysis"
          description="Evidence-linked hypothesis from this case and authorized history."
          data={rootCause}
          error={rootCauseError}
          loading={rootCauseLoading}
          onRetry={loadRootCause}
        >
          {rootCause && <div className="analysis-result">
            <div className="row-between">
              <strong>{rootCause.confidence} confidence</strong>
              <span className="muted small">Generated {new Date(rootCause.generated_at).toLocaleString()}</span>
            </div>
            <h3>{rootCause.root_cause_hypothesis}</h3>
            <p>{rootCause.evidence_summary}</p>
            <h4>Supporting evidence</h4>
            <ul className="evidence-list">
              {rootCause.supporting_evidence.map((evidence, index) => (
                <li key={`${evidence.complaint_id}-${index}`}>
                  <blockquote>“{evidence.evidence}”</blockquote>
                  <span className="muted small">Source: <ComplaintReference complaintId={evidence.complaint_id} /></span>
                </li>
              ))}
            </ul>
            {rootCause.related_complaint_ids.length > 0 && (
              <>
                <h4>Related complaints</h4>
                <div className="reference-list">
                  {rootCause.related_complaint_ids.map((id) => (
                    <ComplaintReference key={id} complaintId={id} />
                  ))}
                </div>
              </>
            )}
            <h4>Investigation steps</h4>
            <ol>
              {rootCause.investigation_steps.map((step, index) => <li key={index}>{step}</li>)}
            </ol>
          </div>}
        </AnalysisPanel>

        <AnalysisPanel
          title="AI recommendations"
          description="Actions grounded in the complaint record; no unsupported cost or time estimates."
          data={recommendations}
          error={recommendationsError}
          loading={recommendationsLoading}
          onRetry={loadRecommendations}
        >
          {recommendations && <div className="recommendation-list">
            {recommendations.recommendations.map((recommendation, index) => (
              <article className="recommendation-card" key={`${recommendation.title}-${index}`}>
                <div className="row-between">
                  <strong>{recommendation.title}</strong>
                  <span className="pill">{recommendation.priority} priority</span>
                </div>
                <span className="eyebrow">{recommendation.action_type}</span>
                <p>{recommendation.action_description}</p>
                <p className="muted small"><strong>Expected benefit:</strong> {recommendation.expected_benefit}</p>
                <p className="muted small">
                  {recommendation.requires_manager_approval
                    ? "Requires manager approval"
                    : "No manager approval flagged"}
                </p>
                <div className="reference-list">
                  {recommendation.supporting_complaint_ids.map((id) => (
                    <ComplaintReference key={id} complaintId={id} />
                  ))}
                </div>
              </article>
            ))}
          </div>}
        </AnalysisPanel>

        {isManager && (
          <section className="card recovery-review">
            <div className="panel-heading">
              <div>
                <h2>Service recovery review</h2>
                <p className="muted small">Separate rule-based simulations use clearly labeled sample estimates.</p>
              </div>
              <button
                type="button"
                className="btn-secondary"
                onClick={createRecoverySimulation}
                disabled={creatingSimulation}
              >
                {creatingSimulation ? "Preparing..." : "Create sample simulation"}
              </button>
            </div>
            {recoveryError && <div className="alert-error" role="alert">{recoveryError}</div>}
            {recoveryActions.length ? (
              <div className="list-stack">
                {recoveryActions.map((recovery) => (
                  <article className="list-item" key={recovery.recovery_id}>
                    <div className="row-between">
                      <strong>{recovery.recovery_id}</strong>
                      <span className="pill">{recovery.approval_status}</span>
                    </div>
                    <p className="muted small">{recovery.estimate_disclaimer}</p>
                    <div className="simulation-options">
                      {(recovery.options || []).map((option) => (
                        <div className="simulation-option" key={option.option_id}>
                          <div>
                            <strong>{option.title}</strong>
                            <p>{option.description}</p>
                            <p className="inline-meta">
                              <span>{option.estimated_resolution_time_label}</span>
                              <span>{option.cost_label}</span>
                            </p>
                          </div>
                          {recovery.approval_status === "Pending Management Approval" && (
                            <button
                              type="button"
                              className="btn-secondary"
                              onClick={() => approveRecovery(recovery, option)}
                              disabled={Boolean(recoveryBusy)}
                            >
                              {recoveryBusy === `${recovery.recovery_id}:${option.option_id}`
                                ? "Approving..."
                                : "Approve option"}
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                    {recovery.approval_status === "Pending Management Approval" && (
                      <button
                        type="button"
                        className="btn-ghost"
                        onClick={() => rejectRecovery(recovery)}
                        disabled={Boolean(recoveryBusy)}
                      >
                        {recoveryBusy === recovery.recovery_id ? "Rejecting..." : "Reject simulation"}
                      </button>
                    )}
                    {recovery.rejection_notes && (
                      <p className="muted small">Manager note: {recovery.rejection_notes}</p>
                    )}
                  </article>
                ))}
              </div>
            ) : (
              !recoveryError && (
                <div className="empty-state">No recovery simulations for this complaint.</div>
              )
            )}
          </section>
        )}
      </div>
    </main>
  );
}
