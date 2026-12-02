import { useState } from 'react'
import { Search, RefreshCw } from 'lucide-react'
import { complaintApi } from '../services/api'
import { dataOf, getErrorMessage, formatDate } from '../utils'
import { StatusBadge, PriorityBadge, LoadingSpinner, ErrorMessage, EmptyState } from '../components'

const stages = ['Submitted', 'Assigned', 'In Progress', 'Resolved', 'Closed']

export default function TrackComplaint() {
  const [id, setId] = useState('')
  const [complaint, setComplaint] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const track = async (event) => {
    if (event) event.preventDefault()
    if (!id.trim()) { setError('Enter a complaint ID.'); return }
    setLoading(true); setError('')
    try { const response = await complaintApi.track(id.trim()); setComplaint(dataOf(response)) }
    catch (err) { setError(getErrorMessage(err)); setComplaint(null) }
    finally { setLoading(false) }
  }

  const currentStatus = complaint?.status || complaint?.current_status
  const currentIndex = stages.findIndex((stage) => stage.toLowerCase() === String(currentStatus || '').toLowerCase())
  const normalizedIndex = currentIndex < 0 ? 0 : currentIndex

  return (
    <div>
      <div className="page-title-row"><div><h1>Complaint Tracking</h1><p>Search and monitor a guest complaint</p></div></div>
      <form className="track-search" onSubmit={track}><div className="search-field"><Search size={18} /><input value={id} onChange={(e) => setId(e.target.value)} placeholder="Enter complaint ID" /></div><button className="primary-button" disabled={loading}>Search</button></form>
      {loading && <LoadingSpinner />}
      {error && <ErrorMessage message={error} />}
      {!loading && !error && !complaint && <div className="panel"><EmptyState title="Ready to track" text="Enter a complaint ID above to view its latest status." /></div>}
      {complaint && <div className="track-layout">
        <div className="panel details-panel"><div className="panel-header"><div><h2>Complaint Details</h2><p>{complaint.complaint_id || complaint.id}</p></div><button className="icon-button" onClick={track} title="Refresh"><RefreshCw size={17} /></button></div><p className="complaint-description">{complaint.description || complaint.complaint_description || 'No description provided.'}</p><div className="detail-grid"><div><span>Category</span><strong>{complaint.category || '—'}</strong></div><div><span>Department</span><strong>{complaint.department || complaint.assigned_department || '—'}</strong></div><div><span>Priority</span><PriorityBadge priority={complaint.priority} /></div><div><span>Status</span><StatusBadge status={currentStatus} /></div><div><span>Submitted</span><strong>{formatDate(complaint.created_at || complaint.submission_date)}</strong></div><div><span>Last updated</span><strong>{formatDate(complaint.updated_at || complaint.last_updated)}</strong></div></div></div>
        <div className="panel progress-panel"><div className="panel-header"><h2>Resolution Progress</h2></div><div className="timeline">{stages.map((stage, index) => <div className={`timeline-step ${index <= normalizedIndex ? 'complete' : ''}`} key={stage}><div className="timeline-dot">{index <= normalizedIndex ? '✓' : index + 1}</div><div><strong>{stage}</strong>{index === normalizedIndex && <span>Current stage</span>}</div></div>)}</div></div>
      </div>}
    </div>
  )
}
