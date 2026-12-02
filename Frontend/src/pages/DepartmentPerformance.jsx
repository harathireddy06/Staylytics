import { useEffect, useState } from 'react'
import { Building2, Clock3, CheckCircle2, AlertCircle, Repeat2 } from 'lucide-react'
import { BarChart, Bar, CartesianGrid, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts'
import { dashboardApi } from '../services/api'
import { asArray, dataOf, getErrorMessage } from '../utils'
import { LoadingSpinner, ErrorMessage, EmptyState } from '../components'

export default function DepartmentPerformance() {
  const [departments, setDepartments] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = async () => {
    setLoading(true); setError('')
    try { setDepartments(asArray(dataOf(await dashboardApi.departmentPerformance()))) } catch (err) { setError(getErrorMessage(err)) } finally { setLoading(false) }
  }
  useEffect(() => { load() }, [])
  if (loading) return <LoadingSpinner label="Loading department performance..." />
  if (error) return <ErrorMessage message={error} onRetry={load} />

  return (
    <div>
      <div className="page-title-row"><div><h1>Department Performance</h1><p>Complaint workload and resolution performance</p></div></div>
      {departments.length ? <>
        <div className="department-grid">{departments.map((item, i) => <article className="department-card" key={item.department || i}><div className="department-card-head"><div className="department-icon"><Building2 size={18} /></div><h2>{item.department || 'Department'}</h2></div><div className="department-metrics"><div><MessageIcon /><span>Total<strong>{item.total_complaints ?? '—'}</strong></span></div><div><AlertCircle size={16} /><span>Pending<strong>{item.pending_complaints ?? '—'}</strong></span></div><div><CheckCircle2 size={16} /><span>Resolved<strong>{item.resolved_complaints ?? '—'}</strong></span></div><div><Clock3 size={16} /><span>Avg. time<strong>{item.average_resolution_time ?? '—'}</strong></span></div></div><div className="resolution-line"><span>Resolution rate</span><strong>{item.resolution_rate != null ? `${item.resolution_rate}%` : '—'}</strong></div><div className="bar"><span style={{ width: item.resolution_rate != null ? `${item.resolution_rate}%` : '0%' }} /></div><div className="recurring-count"><Repeat2 size={15} /> Recurring complaints <strong>{item.recurring_complaint_count ?? '—'}</strong></div></article>)}</div>
        <div className="panel department-chart"><div className="panel-header"><h2>Complaints by Department</h2></div><ResponsiveContainer width="100%" height={300}><BarChart data={departments}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="department" /><YAxis /><Tooltip /><Bar dataKey="total_complaints" fill="#3159a8" radius={[5,5,0,0]} /><Bar dataKey="pending_complaints" fill="#d59a55" radius={[5,5,0,0]} /></BarChart></ResponsiveContainer></div>
      </> : <div className="panel"><EmptyState title="No department data" text="The backend has not returned department statistics." /></div>}
    </div>
  )
}
function MessageIcon() { return <Building2 size={16} /> }
