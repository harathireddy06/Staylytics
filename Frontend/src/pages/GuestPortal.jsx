import { useRef, useState } from 'react'
import { UploadCloud, X, Send, CheckCircle2 } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { complaintApi } from '../services/api'
import { dataOf, getErrorMessage } from '../utils'

export default function GuestPortal() {
  const navigate = useNavigate()
  const inputRef = useRef()
  const [form, setForm] = useState({ guest_name: '', room_number: '', description: '' })
  const [image, setImage] = useState(null)
  const [preview, setPreview] = useState('')
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)

  const selectImage = (event) => {
    const file = event.target.files?.[0]
    if (!file) return
    if (!['image/jpeg', 'image/png'].includes(file.type)) { setError('Please select a JPG, JPEG, or PNG image.'); return }
    if (file.size > 5 * 1024 * 1024) { setError('Image must be 5 MB or smaller.'); return }
    setError(''); setImage(file); setPreview(URL.createObjectURL(file))
  }

  const removeImage = () => { if (preview) URL.revokeObjectURL(preview); setImage(null); setPreview(''); if (inputRef.current) inputRef.current.value = '' }

  const submit = async (event) => {
    event.preventDefault(); setError('')
    if (!form.room_number.trim() || !form.description.trim()) { setError('Room number and complaint description are required.'); return }
    setLoading(true)
    try {
      const payload = new FormData()
      Object.entries(form).forEach(([key, value]) => payload.append(key, value))
      if (image) payload.append('image', image)
      const response = await complaintApi.create(payload)
      setResult(dataOf(response))
    } catch (err) { setError(getErrorMessage(err)) }
    finally { setLoading(false) }
  }

  if (result) return (
    <div className="form-page narrow"><div className="success-card"><div className="success-icon"><CheckCircle2 size={30} /></div><h1>Complaint submitted</h1><p>Your request has been received and assigned a tracking reference.</p><div className="reference-box"><span>Complaint ID</span><strong>{result.complaint_id || result.id || 'Pending'}</strong><span>Current status</span><strong>{result.status || 'Submitted'}</strong></div><div className="button-row"><button className="primary-button" onClick={() => navigate('/track')}>Track Complaint</button><button className="secondary-button" onClick={() => { setResult(null); setForm({ guest_name: '', room_number: '', description: '' }); removeImage() }}>Submit another</button></div></div></div>
  )

  return (
    <div className="form-page">
      <div className="page-title-row"><div><h1>Guest Complaint Portal</h1><p>Tell us how we can improve your stay</p></div></div>
      <form className="panel complaint-form" onSubmit={submit}>
        {error && <div className="form-error">{error}</div>}
        <div className="form-grid">
          <label>Guest name <span>(optional)</span><input value={form.guest_name} onChange={(e) => setForm({...form, guest_name: e.target.value})} placeholder="Enter your name" /></label>
          <label>Room number <b>*</b><input value={form.room_number} onChange={(e) => setForm({...form, room_number: e.target.value})} placeholder="e.g. 205" /></label>
        </div>
        <label>Complaint description <b>*</b><textarea value={form.description} onChange={(e) => setForm({...form, description: e.target.value})} placeholder="Describe the issue and when it occurred..." rows={6} /></label>
        <label>Upload image <span>(optional)</span></label>
        {preview ? <div className="image-preview"><img src={preview} alt="Complaint preview" /><button type="button" onClick={removeImage} aria-label="Remove image"><X size={17} /></button></div> : <button type="button" className="upload-box" onClick={() => inputRef.current?.click()}><UploadCloud size={26} /><strong>Choose an image</strong><span>JPG, JPEG or PNG, up to 5 MB</span></button>}
        <input ref={inputRef} className="hidden-input" type="file" accept=".jpg,.jpeg,.png,image/jpeg,image/png" onChange={selectImage} />
        <button className="primary-button submit-button" disabled={loading}>{loading ? 'Submitting...' : <><Send size={17} /> Submit Complaint</>}</button>
      </form>
    </div>
  )
}
