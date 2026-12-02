import { useEffect, useState } from 'react'
import { BrainCircuit, CheckCircle2, FileText, MapPin, Building2, ChevronRight } from 'lucide-react'
import { complaintApi } from '../services/api'
import { asArray, dataOf, getErrorMessage } from '../utils'
import { LoadingSpinner, ErrorMessage, EmptyState } from '../components'

export default function RootCause() {
  const [causes, setCauses] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try { const response = await complaintApi.rootCause(); const body = dataOf(response); setCauses(asArray(body.root_causes || body.causes || body)) } catch (err) { setError(getErrorMessage(err)) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])
  if (loading) return <LoadingSpinner label="Loading root-cause intelligence..." />
  if (error) return <ErrorMessage message={error} onRetry={load} />

  return (
    <div>
      <div className="page-title-row"><div><h1>Root-Cause Intelligence</h1><p>Backend-generated hypotheses with supporting evidence</p></div></div>
      {causes.length ? <div className="root-grid">{causes.map((cause, i) => {
        const evidence = asArray(cause.supporting_evidence || cause.evidence)
        const related = asArray(cause.related_complaint_ids)
        return <article className="root-card" key={cause.id || i}><div className="root-card-header"><div className="root-icon"><BrainCircuit size={21} /></div><span className={cause.confirmed ? 'confirmed' : 'hypothesis'}>{cause.confirmed ? 'Confirmed root cause' : 'AI hypothesis'}</span></div><h2>{cause.hypothesis || cause.possible_root_cause || cause.root_cause || 'Possible root cause'}</h2>{cause.confidence_level != null && <div className="confidence-bar"><div><span>Confidence</span><strong>{typeof cause.confidence_level === 'number' ? `${cause.confidence_level}%` : cause.confidence_level}</strong></div><div className="bar"><span style={{ width: typeof cause.confidence_level === 'number' ? `${cause.confidence_level}%` : '50%' }} /></div></div>}<div className="evidence"><h3><FileText size={16} /> Supporting evidence</h3>{evidence.length ? evidence.map((item, j) => <p key={j}>{typeof item === 'string' ? item : item.description || item.text}</p>) : <p>No evidence supplied by the backend.</p>}</div>{related.length > 0 && <p className="related-ids"><strong>Related complaints:</strong> {related.join(', ')}</p>}<div className="root-meta"><div><Building2 size={16} /><span>Affected department<strong>{cause.department || cause.affected_department || '—'}</strong></span></div><div><MapPin size={16} /><span>Affected location<strong>{cause.location || cause.affected_location || '—'}</strong></span></div></div>{(cause.recommended_investigation || cause.investigation) && <div className="recommendation"><span>Recommended investigation</span><p>{cause.recommended_investigation || cause.investigation}</p></div>}<div className="action-links"><button className="secondary-button">View Evidence <ChevronRight size={15} /></button><button className="secondary-button">View Related Complaints</button><button className="primary-button"><CheckCircle2 size={16} /> Mark as Investigated</button></div></article>
      })}</div> : <div className="panel"><EmptyState title="No root-cause analysis available" text="The backend has not returned any hypotheses." /></div>}
    </div>
  )
}
