import React, { useCallback, useEffect, useState } from "react";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

export default function StaffDashboardPage() {
  const { user } = useAuth();
  const [summary, setSummary] = useState(null);
  const [dna, setDna] = useState(null);
  const [rootCauses, setRootCauses] = useState(null);
  const [simulation, setSimulation] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadIntelligence = useCallback(async () => {
    setError("");
    try {
      const [sumData, dnaData, rcData] = await Promise.all([
        apiFetch("/dashboard/summary"),
        apiFetch("/dna/patterns"),
        apiFetch("/root-cause/analyze?use_ai_refinement=false"),
      ]);
      setSummary(sumData);
      setDna(dnaData);
      setRootCauses(rcData);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadIntelligence();
  }, [loadIntelligence]);

  const runSampleSimulation = async () => {
    setError("");
    setNotice("");
    try {
      const sim = await apiFetch("/recovery/simulate", {
        method: "POST",
        body: JSON.stringify({
          complaint_description: "The AC in my room is not working.",
          room_number: "305",
          category: "Maintenance",
          urgency: "High",
          guest_tier: "VIP",
        }),
      });
      setSimulation(sim);
    } catch (err) {
      setError(err.message);
    }
  };

  const approveOption = async (optionId) => {
    if (!simulation) return;
    setError("");
    try {
      const res = await apiFetch("/recovery/approve", {
        method: "POST",
        body: JSON.stringify({
          recovery_id: simulation.recovery_id,
          selected_option_id: optionId,
          approved_by: user.full_name,
          approval_notes: "Approved from Management Dashboard.",
        }),
      });
      setSimulation(res.recovery);
      setNotice(`Recovery plan ${res.recovery.recovery_id} approved.`);
      await loadIntelligence();
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="container">
      <div className="row-between" style={{ marginBottom: "1rem" }}>
        <div>
          <h1>Management & Operations Intelligence</h1>
          <p className="muted">
            Signed in as <strong>{user.full_name}</strong> · Role: <strong>{user.role}</strong>
          </p>
        </div>
        <button type="button" className="btn-primary" onClick={runSampleSimulation}>
          Simulate Service Recovery
        </button>
      </div>

      {error && <div className="alert-error">{error}</div>}
      {notice && <div className="alert-success">{notice}</div>}

      {summary && (
        <div className="kpi-grid">
          <div className="card kpi-card">
            <span className="muted small">Total Complaints</span>
            <strong>{summary.total_complaints}</strong>
          </div>
          <div className="card kpi-card">
            <span className="muted small">Pending</span>
            <strong>{summary.pending_complaints}</strong>
          </div>
          <div className="card kpi-card">
            <span className="muted small">High Priority</span>
            <strong>{summary.high_priority_complaints}</strong>
          </div>
          <div className="card kpi-card">
            <span className="muted small">Recurring DNA Cases</span>
            <strong>{summary.recurring_complaint_count}</strong>
          </div>
        </div>
      )}

      {simulation && (
        <section className="card" style={{ marginTop: "1rem" }}>
          <h2>
            Recovery Simulation ({simulation.recovery_id}) —{" "}
            <span className="pill">{simulation.approval_status}</span>
          </h2>
          <p className="muted small">{simulation.estimate_disclaimer}</p>
          <div className="list-stack">
            {simulation.options.map((opt) => (
              <div key={opt.option_id} className="list-item row-between">
                <div>
                  <strong>
                    #{opt.recommended_rank} {opt.title}
                  </strong>
                  <p className="muted small">
                    {opt.estimated_resolution_time_label} · {opt.cost_label} · Score:{" "}
                    {opt.composite_score}
                  </p>
                </div>
                {user.role === "manager" && simulation.approval_status !== "Approved" && (
                  <button
                    type="button"
                    className="btn-primary"
                    onClick={() => approveOption(opt.option_id)}
                  >
                    Approve (Manager)
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      <div className="grid-two" style={{ marginTop: "1rem" }}>
        <section className="card">
          <h2>Complaint DNA Clusters ({dna?.cluster_count ?? 0})</h2>
          <div className="list-stack">
            {(dna?.clusters || []).map((cl) => (
              <div key={cl.dna_id} className="list-item">
                <div className="row-between">
                  <strong>{cl.pattern_title}</strong>
                  <span className="pill">{cl.complaint_count} cases</span>
                </div>
                <p className="muted small">
                  Rooms: {cl.affected_rooms.join(", ")} · Avg Similarity:{" "}
                  {cl.avg_internal_similarity}
                </p>
              </div>
            ))}
          </div>
        </section>

        <section className="card">
          <h2>Root-Cause Hypotheses ({rootCauses?.hypothesis_count ?? 0})</h2>
          <p className="muted small">{rootCauses?.disclaimer}</p>
          <div className="list-stack">
            {(rootCauses?.hypotheses || []).map((h) => (
              <div key={h.hypothesis_id} className="list-item">
                <div className="row-between">
                  <strong>{h.hypothesis_id}</strong>
                  <span className="pill">{h.confidence_level} Confidence</span>
                </div>
                <p>{h.possible_root_cause}</p>
                <p className="muted small">{h.evidence_summary}</p>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
