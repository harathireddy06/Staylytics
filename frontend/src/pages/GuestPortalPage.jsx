import React, { useCallback, useEffect, useState } from "react";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

export default function GuestPortalPage() {
  const { user } = useAuth();
  const [roomNumber, setRoomNumber] = useState(user?.room_number || "");
  const [description, setDescription] = useState("");
  const [imageFile, setImageFile] = useState(null);
  const [complaints, setComplaints] = useState([]);
  const [selectedTrack, setSelectedTrack] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadMyComplaints = useCallback(async () => {
    try {
      const data = await apiFetch("/complaints");
      setComplaints(data.complaints || []);
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadMyComplaints();
  }, [loadMyComplaints]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setMessage("");
    setError("");
    setSubmitting(true);

    try {
      let result;
      if (imageFile) {
        const formData = new FormData();
        formData.append("room_number", roomNumber.trim());
        formData.append("description", description.trim());
        formData.append("guest_name", user.full_name);
        formData.append("image", imageFile);
        result = await apiFetch("/complaints/submit-with-image", {
          method: "POST",
          body: formData,
        });
      } else {
        result = await apiFetch("/complaints", {
          method: "POST",
          body: JSON.stringify({
            guest_name: user.full_name,
            room_number: roomNumber.trim(),
            description: description.trim(),
          }),
        });
      }
      setMessage(
        `Submitted ${result.complaint_id} (${result.category} -> ${result.department}, Urgency: ${result.urgency})`
      );
      setDescription("");
      setImageFile(null);
      await loadMyComplaints();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const viewTracking = async (complaintId) => {
    try {
      const track = await apiFetch(`/complaints/${complaintId}/track`);
      setSelectedTrack(track);
    } catch (err) {
      setError(err.message);
    }
  };

  return (
    <div className="container">
      <div className="grid-two">
        <section className="card">
          <h2>Submit a Guest Complaint</h2>
          <p className="muted">
            Authenticated as <strong>{user.full_name}</strong> ({user.role})
          </p>
          {message && <div className="alert-success">{message}</div>}
          {error && <div className="alert-error">{error}</div>}

          <form onSubmit={handleSubmit} className="form-stack">
            <label>
              Room Number
              <input
                type="text"
                value={roomNumber}
                onChange={(e) => setRoomNumber(e.target.value)}
                placeholder="e.g. 305"
                required
              />
            </label>

            <label>
              Complaint Description
              <textarea
                rows={4}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe the issue..."
                required
              />
            </label>

            <label>
              Optional Photo (JPG, PNG, WEBP, max 5MB)
              <input
                type="file"
                accept=".jpg,.jpeg,.png,.webp"
                onChange={(e) => setImageFile(e.target.files?.[0] || null)}
              />
            </label>

            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Analyzing & Submitting..." : "Submit Complaint"}
            </button>
          </form>
        </section>

        <section className="card">
          <h2>My Submitted Complaints ({complaints.length})</h2>
          {complaints.length === 0 ? (
            <p className="muted">No complaints submitted under your account yet.</p>
          ) : (
            <div className="list-stack">
              {complaints.map((c) => (
                <div key={c.complaint_id} className="list-item">
                  <div className="row-between">
                    <strong>{c.complaint_id}</strong>
                    <span className="pill">{c.status}</span>
                  </div>
                  <p className="muted small">
                    Room {c.room_number} · {c.category} · {c.urgency}
                  </p>
                  <p>{c.description}</p>
                  <button
                    type="button"
                    className="btn-chip"
                    onClick={() => viewTracking(c.complaint_id)}
                  >
                    Track Timeline
                  </button>
                </div>
              ))}
            </div>
          )}

          {selectedTrack && (
            <div className="tracking-box">
              <h3>Timeline: {selectedTrack.complaint_id}</h3>
              <p className="muted small">
                Assigned to {selectedTrack.department} · SLA {selectedTrack.sla_hours}h
              </p>
              <ul>
                {selectedTrack.status_history.map((h, idx) => (
                  <li key={idx}>
                    <strong>{h.status}</strong> — {h.timestamp} ({h.updated_by})
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
