import React, { useCallback, useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/authClient";
import { useAuth } from "../context/AuthContext";

export default function GuestPortalPage() {
  const { user } = useAuth();
  const [roomNumber, setRoomNumber] = useState(user?.room_number || "");
  const [description, setDescription] = useState("");
  const [imageFile, setImageFile] = useState(null);
  const [complaints, setComplaints] = useState([]);
  const [selectedTrack, setSelectedTrack] = useState(null);
  const [feedbackById, setFeedbackById] = useState({});
  const [feedbackForms, setFeedbackForms] = useState({});
  const [sendingFeedback, setSendingFeedback] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [loading, setLoading] = useState(true);
  const imageInputRef = useRef(null);

  const loadMyComplaints = useCallback(async () => {
    setLoading(true);
    try {
      const data = await apiFetch("/complaints");
      setComplaints(data.complaints || []);
    } catch (err) {
      setError(err.message || "Unable to load your requests.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMyComplaints();
  }, [loadMyComplaints]);

  useEffect(() => {
    const resolvedComplaints = complaints.filter(
      (complaint) => complaint.status === "Resolved" || complaint.status === "Closed"
    );
    if (!resolvedComplaints.length) return;

    Promise.all(
      resolvedComplaints.map(async (complaint) => {
        const data = await apiFetch(`/complaints/${complaint.complaint_id}/feedback`);
        return [complaint.complaint_id, data.feedback];
      })
    )
      .then((entries) => {
        setFeedbackById((current) => ({ ...current, ...Object.fromEntries(entries) }));
      })
      .catch((err) => setError(err.message || "Unable to load feedback status."));
  }, [complaints]);

  const handleImageChange = (event) => {
    const file = event.target.files?.[0] || null;
    if (file && file.size > 5 * 1024 * 1024) {
      setError("Choose an image smaller than 5 MB.");
      event.target.value = "";
      setImageFile(null);
      return;
    }
    setError("");
    setImageFile(file);
  };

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
      if (imageInputRef.current) imageInputRef.current.value = "";
      await loadMyComplaints();
    } catch (err) {
      setError(err.message || "Unable to submit your request.");
    } finally {
      setSubmitting(false);
    }
  };

  const viewTracking = async (complaintId) => {
    if (selectedTrack?.complaint_id === complaintId) {
      setSelectedTrack(null);
      return;
    }
    try {
      const track = await apiFetch(`/complaints/${complaintId}/track`);
      setSelectedTrack(track);
    } catch (err) {
      setError(err.message || "Unable to load the request timeline.");
    }
  };

  const submitFeedback = async (complaintId) => {
    const form = feedbackForms[complaintId] || { rating: "5", comments: "", resolved: true };
    setError("");
    setSendingFeedback(complaintId);
    try {
      const data = await apiFetch("/complaints/feedback", {
        method: "POST",
        body: JSON.stringify({
          complaint_id: complaintId,
          rating: Number(form.rating),
          comments: form.comments,
          resolved_satisfactorily: form.resolved,
        }),
      });
      setFeedbackById((current) => ({ ...current, [complaintId]: data.feedback }));
      setMessage("Thank you. Your feedback has been recorded.");
    } catch (err) {
      setError(err.message || "Unable to submit your feedback.");
    } finally {
      setSendingFeedback(null);
    }
  };

  const updateFeedbackForm = (complaintId, updates) => {
    setFeedbackForms((current) => ({
      ...current,
      [complaintId]: {
        rating: "5",
        comments: "",
        resolved: true,
        ...current[complaintId],
        ...updates,
      },
    }));
  };

  return (
    <main className="container">
      <header className="page-header">
        <div>
          <span className="eyebrow">Guest portal</span>
          <h1>How can we help?</h1>
          <p className="muted">Tell us what needs attention. We’ll keep you updated.</p>
        </div>
        <span className="pill">Signed in as {user.full_name}</span>
      </header>

      {message && <div className="alert-success" role="status">{message}</div>}
      {error && <div className="alert-error" role="alert">{error}</div>}

      <div className="portal-grid">
        <section className="card">
          <div className="panel-heading">
            <div>
              <h2>New request</h2>
              <p className="muted small">Share a few details so our team can help.</p>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="form-stack">
            <label>
              Room number
              <input
                type="text"
                value={roomNumber}
                onChange={(e) => setRoomNumber(e.target.value)}
                placeholder="For example, 305"
                required
              />
            </label>

            <label>
              What happened?
              <textarea
                rows={4}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Describe the issue and when you noticed it."
                required
              />
            </label>

            <label>
              Add a photo <span className="muted small">Optional · JPG, PNG or WEBP · up to 5 MB</span>
              <input
                ref={imageInputRef}
                type="file"
                accept=".jpg,.jpeg,.png,.webp"
                onChange={handleImageChange}
              />
            </label>

            <button type="submit" className="btn-primary" disabled={submitting}>
              {submitting ? "Sending request..." : "Send request"}
            </button>
          </form>
        </section>

        <section className="card">
          <div className="panel-heading">
            <div>
              <h2>Your requests</h2>
              <p className="muted small">Follow progress and view updates.</p>
            </div>
            <div className="panel-actions">
              <button
                type="button"
                className="btn-chip"
                onClick={loadMyComplaints}
                disabled={loading}
              >
                {loading ? "Loading..." : "Refresh"}
              </button>
              <span className="pill">{complaints.length}</span>
            </div>
          </div>
          {loading ? (
            <div className="loading-state">Loading your requests...</div>
          ) : complaints.length === 0 ? (
            <div className="empty-state">
              <strong>No requests yet</strong>
              Your submitted requests will appear here.
            </div>
          ) : (
            <div className="list-stack">
              {complaints.map((complaint) => (
                <article key={complaint.complaint_id} className="complaint-card">
                  <div className="row-between">
                    <div>
                      <strong>{complaint.category || "Guest request"}</strong>
                      <p className="muted small">{complaint.complaint_id}</p>
                    </div>
                    <span
                      className="pill status-pill"
                      data-status={(complaint.status || "").toLowerCase()}
                    >
                      {complaint.status}
                    </span>
                  </div>
                  <p className="muted small">
                    Room {complaint.room_number} · {complaint.urgency} priority
                  </p>
                  <p>{complaint.description}</p>
                  <button
                    type="button"
                    className="btn-chip"
                    onClick={() => viewTracking(complaint.complaint_id)}
                  >
                    {selectedTrack?.complaint_id === complaint.complaint_id
                      ? "Hide updates"
                      : "View updates"}
                  </button>

                  {selectedTrack?.complaint_id === complaint.complaint_id && (
                    <div className="tracking-box">
                      <h3>Request updates</h3>
                      <p className="muted small">
                        Assigned to {selectedTrack.department} · SLA {selectedTrack.sla_hours}h
                      </p>
                      <ul>
                        {selectedTrack.status_history.map((history, index) => (
                          <li key={`${history.timestamp}-${index}`}>
                            <strong>{history.status}</strong> · {history.timestamp}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(complaint.status === "Resolved" || complaint.status === "Closed") && (
                    <div className="feedback-box">
                      <h3>Resolution feedback</h3>
                      {feedbackById[complaint.complaint_id] ? (
                        <p className="muted small">
                          Thank you for your {feedbackById[complaint.complaint_id].rating}-star feedback.
                        </p>
                      ) : (
                        <div className="feedback-form">
                          <label>
                            Rating
                            <select
                              value={
                                feedbackForms[complaint.complaint_id]?.rating || "5"
                              }
                              onChange={(event) =>
                                updateFeedbackForm(complaint.complaint_id, {
                                  rating: event.target.value,
                                })
                              }
                            >
                              {[5, 4, 3, 2, 1].map((rating) => (
                                <option key={rating} value={rating}>
                                  {rating} {rating === 1 ? "star" : "stars"}
                                </option>
                              ))}
                            </select>
                          </label>
                          <label>
                            Comments <span className="muted small">Optional</span>
                            <textarea
                              rows={2}
                              maxLength={1000}
                              value={feedbackForms[complaint.complaint_id]?.comments || ""}
                              onChange={(event) =>
                                updateFeedbackForm(complaint.complaint_id, {
                                  comments: event.target.value,
                                })
                              }
                            />
                          </label>
                          <label className="checkbox-label">
                            <input
                              type="checkbox"
                              checked={
                                feedbackForms[complaint.complaint_id]?.resolved !== false
                              }
                              onChange={(event) =>
                                updateFeedbackForm(complaint.complaint_id, {
                                  resolved: event.target.checked,
                                })
                              }
                            />
                            The resolution was satisfactory
                          </label>
                          <button
                            type="button"
                            className="btn-secondary"
                            onClick={() => submitFeedback(complaint.complaint_id)}
                            disabled={sendingFeedback === complaint.complaint_id}
                          >
                            {sendingFeedback === complaint.complaint_id
                              ? "Sending..."
                              : "Send feedback"}
                          </button>
                        </div>
                      )}
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
      </div>
    </main>
  );
}
