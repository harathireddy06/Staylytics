import { useEffect, useState } from 'react'
import { WandSparkles, Clock3, DollarSign, Heart, AlertTriangle, CheckCircle2 } from 'lucide-react'
import { complaintApi, recoveryApi } from '../services/api'
import { asArray, dataOf, getErrorMessage } from '../utils'
import { LoadingSpinner, ErrorMessage, EmptyState } from '../components'

export default function RecoverySimulator() {
  const [complaints, setComplaints] = useState([])
  const [selectedId, setSelectedId] = useState('')
  const [options, setOptions] = useState([])
  const [selectedAction, setSelectedAction] = useState(null)
  const [loadingComplaints, setLoadingComplaints] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [submitted, setSubmitted] = useState(false)

  useEffect(() => {
    complaintApi.list().then((response) => setComplaints(asArray(response))).catch((err) => setError(getErrorMessage(err))).finally(() => setLoadingComplaints(false))
  }, [])

  const generate = async () => {
    if (!selectedId) { setError('Select a complaint before generating options.'); return }
    setLoading(true); setError(''); setSubmitted(false)
    try {
      const response = await recoveryApi.simulate({ complaint_id: selectedId })
      const body = dataOf(response)
      setOptions(asArray(body.options || body.recovery_options))
    } catch (err) { setError(getErrorMessage(err)); setOptions([]) } finally { setLoading(false) }
  }

  const submitApproval = () => {
    if (!selectedAction) { setError('Select a recovery action first.'); return }
    setError(''); setSubmitted(true)
  }

  return (
    <div>
      <div className="page-title-row"><div><h1>Service Recovery Simulator</h1><p>Compare AI-assisted recovery options for a complaint</p></div></div>
      <div className="simulator-controls panel">
        <div><label>Select complaint</label>{loadingComplaints ? <LoadingSpinner /> : <select value={selectedId} onChange={(e) => { setSelectedId(e.target.value); setOptions([]); setSelectedAction(null) }}><option value="">Choose a complaint</option>{complaints.map((item, i) => <option key={item.complaint_id || item.id || i} value={item.complaint_id || item.id}>{item.complaint_id || item.id} — {item.description || item.category || 'Complaint'}</option>)}</select>}</div>
        <button className="primary-button" onClick={generate} disabled={loading}><WandSparkles size={17} /> {loading ? 'Generating...' : 'Generate Recovery Options'}</button>
      </div>
      {error && <ErrorMessage message={error} />}
      {submitted && <div className="form-success"><CheckCircle2 size={18} /> Recovery action submitted for management approval.</div>}
      {options.length ? <><div className="recovery-grid">{options.map((option, i) => {
        const isSelected = selectedAction === option
        return <article className={`recovery-card ${isSelected ? 'selected' : ''}`} key={option.id || i}><div className="recovery-card-head"><span>Option {String.fromCharCode(65 + i)}</span>{isSelected && <strong><CheckCircle2 size={15} /> Selected</strong>}</div><h2>{option.name || option.action || 'Recovery action'}</h2><p>{option.description || 'Backend recovery estimate.'}</p><div className="recovery-metrics"><Metric icon={Clock3} label="Resolution time" value={option.estimated_resolution_time || option.resolution_time} /><Metric icon={DollarSign} label="Estimated cost" value={option.estimated_cost || option.cost} /><Metric icon={Heart} label="Guest satisfaction" value={option.guest_satisfaction_potential || option.satisfaction_potential} /><Metric icon={AlertTriangle} label="Recurrence risk" value={option.recurrence_risk} /></div><button className={isSelected ? 'primary-button full' : 'secondary-button full'} onClick={() => setSelectedAction(option)}>{isSelected ? 'Selected Recovery Action' : 'Select Recovery Action'}</button></article>
      })}</div><div className="approval-bar"><div><strong>Selected action</strong><span>{selectedAction ? selectedAction.name || selectedAction.action : 'None selected'}</span></div><button className="primary-button" onClick={submitApproval} disabled={!selectedAction}>Submit for Approval</button></div></> : !loading && !error && <div className="panel"><EmptyState title="No recovery options yet" text="Select a complaint and generate options from the backend." /></div>}
    </div>
  )
}
function Metric({ icon: Icon, label, value }) { return <div><Icon size={16} /><span>{label}<strong>{value ?? 'Not provided'}</strong></span></div> }
