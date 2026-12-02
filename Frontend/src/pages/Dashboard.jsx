import { useCallback, useEffect, useState } from 'react'
import { MessageSquareWarning, Clock3, CheckCircle2, AlertTriangle, Timer, Repeat2, Eye, Sparkles } from 'lucide-react'
import { BarChart, Bar, LineChart, Line, PieChart, Pie, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts'
import { dashboardApi, complaintApi } from '../services/api'
import { asArray, dataOf, formatDate, getErrorMessage } from '../utils'
import { StatCard, StatusBadge, PriorityBadge, LoadingSpinner, ErrorMessage, EmptyState } from '../components'

const COLORS = ['#3159a8', '#6d8fd3', '#91a9d8', '#b8c7e2', '#d7dfef']

export default function Dashboard() {
  const [summary, setSummary] = useState({})
  const [complaints, setComplaints] = useState([])
  const [trends, setTrends] = useState([])
  const [department, setDepartment] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [summaryRes, complaintsRes, trendsRes, deptRes] = await Promise.all([
        dashboardApi.summary(), complaintApi.list(), dashboardApi.trends(), dashboardApi.departmentPerformance(),
      ])
      setSummary(dataOf(summaryRes))
      setComplaints(asArray(complaintsRes))
      setTrends(asArray(dataOf(trendsRes)))
      setDepartment(asArray(dataOf(deptRes)))
    } catch (err) { setError(getErrorMessage(err)) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { load() }, [load])
  if (loading) return <LoadingSpinner label="Loading management overview..." />
  if (error) return <ErrorMessage message={error} onRetry={load} />

  const categories = asArray(summary.categories)
  const insights = asArray(summary.ai_insights || summary.insights)
  const trendData = trends.length ? trends : asArray(summary.trends)

  return (
    <div>
      <div className="page-title-row"><div><h1>Management Dashboard</h1><p>Guest complaint operations and service health</p></div><button className="secondary-button" onClick={load}>Refresh</button></div>
      <div className="stats-grid">
        <StatCard icon={MessageSquareWarning} label="Total Complaints" value={summary.total_complaints} />
        <StatCard icon={Clock3} label="Pending" value={summary.pending_complaints} tone="orange" />
        <StatCard icon={CheckCircle2} label="Resolved" value={summary.resolved_complaints} tone="green" />
        <StatCard icon={AlertTriangle} label="High Priority" value={summary.high_priority_complaints} tone="red" />
        <StatCard icon={Timer} label="Avg. Resolution" value={summary.average_resolution_time} tone="purple" />
        <StatCard icon={Repeat2} label="Recurring" value={summary.recurring_complaints} tone="blue" />
      </div>

      <div className="chart-grid">
        <ChartCard title="Complaint Categories">
          {categories.length ? <ResponsiveContainer width="100%" height={220}><PieChart><Pie data={categories} dataKey="count" nameKey="category" innerRadius={55} outerRadius={82} paddingAngle={2}>{categories.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}</Pie><Tooltip /></PieChart></ResponsiveContainer> : <EmptyState />}
        </ChartCard>
        <ChartCard title="Department-wise Complaints">
          {department.length ? <ResponsiveContainer width="100%" height={220}><BarChart data={department}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="department" tick={{ fontSize: 11 }} /><YAxis /><Tooltip /><Bar dataKey="total_complaints" fill="#3159a8" radius={[5,5,0,0]} /></BarChart></ResponsiveContainer> : <EmptyState />}
        </ChartCard>
        <ChartCard title="Complaint Trends" wide>
          {trendData.length ? <ResponsiveContainer width="100%" height={220}><LineChart data={trendData}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="date" /><YAxis /><Tooltip /><Line type="monotone" dataKey="count" stroke="#3159a8" strokeWidth={3} dot={false} /></LineChart></ResponsiveContainer> : <EmptyState />}
        </ChartCard>
      </div>

      <div className="dashboard-bottom">
        <div className="panel table-panel">
          <div className="panel-header"><div><h2>Recent Complaints</h2><p>Latest guest submissions</p></div></div>
          {complaints.length ? <div className="table-wrap"><table><thead><tr><th>Complaint ID</th><th>Category</th><th>Department</th><th>Priority</th><th>Status</th><th>Date</th><th /></tr></thead><tbody>{complaints.slice(0, 8).map((item, index) => <tr key={item.id || item.complaint_id || index}><td><strong>{item.complaint_id || item.id}</strong></td><td>{item.category || '—'}</td><td>{item.department || item.assigned_department || '—'}</td><td><PriorityBadge priority={item.priority} /></td><td><StatusBadge status={item.status} /></td><td>{formatDate(item.created_at || item.submission_date)}</td><td><button className="text-button">View <Eye size={14} /></button></td></tr>)}</tbody></table></div> : <EmptyState text="No complaints have been submitted." />}
        </div>
        <div className="panel insight-panel"><div className="panel-header"><div className="insight-heading"><Sparkles size={18} /><h2>AI Insights</h2></div></div>
          {insights.length ? <div className="insight-list">{insights.map((insight, i) => <div className="insight-item" key={i}><span>{i + 1}</span><p>{typeof insight === 'string' ? insight : insight.title || insight.description}</p></div>)}</div> : <EmptyState title="No AI insights" text="The backend has not provided any insights." />}
        </div>
      </div>
    </div>
  )
}

function ChartCard({ title, wide, children }) {
  return <div className={`panel chart-card ${wide ? 'chart-wide' : ''}`}><div className="panel-header"><h2>{title}</h2></div>{children}</div>
}
