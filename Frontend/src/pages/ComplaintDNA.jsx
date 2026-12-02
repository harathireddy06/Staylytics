import { useEffect, useState } from 'react'
import { Fingerprint, Repeat2, Building2, MapPin, Calendar } from 'lucide-react'
import { complaintApi } from '../services/api'
import { asArray, dataOf, getErrorMessage, formatDate } from '../utils'
import { LoadingSpinner, ErrorMessage, EmptyState } from '../components'

export default function ComplaintDNA() {
  const [data, setData] = useState({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try { setData(dataOf(await complaintApi.dna())) } catch (err) { setError(getErrorMessage(err)) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])

  if (loading) return <LoadingSpinner label="Analyzing complaint patterns..." />
  if (error) return <ErrorMessage message={error} onRetry={load} />
  const patterns = asArray(data.patterns)
  const departments = asArray(data.department_patterns)
  const locations = asArray(data.location_patterns)

  return (
    <div>
      <div className="page-title-row"><div><h1>Complaint DNA</h1><p>Recurring patterns discovered from complaints</p></div></div>
      <div className="stats-grid four">
        <div className="stat-card"><div className="stat-icon blue"><Fingerprint size={20} /></div><div><span>Detected Patterns</span><strong>{data.total_patterns ?? patterns.length}</strong></div></div>
        <div className="stat-card"><div className="stat-icon orange"><Repeat2 size={20} /></div><div><span>Most Frequent Issue</span><strong className="small-value">{data.most_frequent_issue || '—'}</strong></div></div>
        <div className="stat-card"><div className="stat-icon green"><Building2 size={20} /></div><div><span>Department Patterns</span><strong>{departments.length}</strong></div></div>
        <div className="stat-card"><div className="stat-icon purple"><MapPin size={20} /></div><div><span>Location Patterns</span><strong>{locations.length}</strong></div></div>
      </div>
      <div className="pattern-layout">
        <div className="panel"><div className="panel-header"><h2>Similar Complaint Groups</h2></div>{patterns.length ? <div className="pattern-grid">{patterns.map((pattern, i) => <article className="pattern-card" key={pattern.id || i}><div className="pattern-card-top"><div className="pattern-icon"><Fingerprint size={20} /></div>{pattern.similarity_score != null && <span className="confidence">{pattern.similarity_score}% similarity</span>}</div><h3>{pattern.name || pattern.pattern_name || 'Recurring complaint pattern'}</h3><div className="pattern-count"><strong>{pattern.related_count ?? asArray(pattern.related_complaint_ids).length}</strong><span>related complaints</span></div><dl><div><dt>Category</dt><dd>{pattern.category || pattern.common_category || '—'}</dd></div><div><dt>Department</dt><dd>{pattern.department || '—'}</dd></div><div><dt>Location</dt><dd>{pattern.location || '—'}</dd></div><div><dt>First reported</dt><dd>{formatDate(pattern.first_reported)}</dd></div><div><dt>Last reported</dt><dd>{formatDate(pattern.last_reported)}</dd></div></dl>{pattern.related_complaint_ids?.length && <p className="related-ids">{pattern.related_complaint_ids.join(', ')}</p>}<button className="secondary-button full">View Pattern Details</button></article>)}</div> : <EmptyState title="No recurring patterns detected" />}</div>
        <div className="panel side-panel"><div className="panel-header"><h2>Pattern Distribution</h2></div><h3>By Department</h3>{departments.length ? departments.map((item, i) => <div className="distribution-row" key={i}><span>{item.department || item.name}</span><strong>{item.count}</strong></div>) : <EmptyState />}<h3>By Location</h3>{locations.length ? locations.map((item, i) => <div className="distribution-row" key={i}><span>{item.location || item.name}</span><strong>{item.count}</strong></div>) : <EmptyState />}</div>
      </div>
    </div>
  )
}
