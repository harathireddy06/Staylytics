import { AlertCircle, LoaderCircle, Inbox, RefreshCw } from 'lucide-react'

export function LoadingSpinner({ label = 'Loading...' }) {
  return <div className="loading"><LoaderCircle className="spin" size={22} /><span>{label}</span></div>
}

export function ErrorMessage({ message, onRetry }) {
  return <div className="error-box"><AlertCircle size={20} /><div><strong>Could not load data</strong><p>{message}</p></div>{onRetry && <button className="icon-button" onClick={onRetry} title="Retry"><RefreshCw size={17} /></button>}</div>
}

export function EmptyState({ title = 'No data found', text = 'There is nothing to display yet.' }) {
  return <div className="empty"><Inbox size={28} /><strong>{title}</strong><p>{text}</p></div>
}

export function StatCard({ icon: Icon, label, value, tone = 'blue' }) {
  return <div className="stat-card"><div className={`stat-icon ${tone}`}>{Icon && <Icon size={20} />}</div><div><span>{label}</span><strong>{value ?? '—'}</strong></div></div>
}

export function StatusBadge({ status }) {
  const name = String(status || 'Unknown').toLowerCase()
  return <span className={`badge status-${name.replace(/\s+/g, '-')}`}>{status || 'Unknown'}</span>
}

export function PriorityBadge({ priority }) {
  const name = String(priority || 'normal').toLowerCase()
  return <span className={`badge priority-${name}`}>{priority || 'Normal'}</span>
}
