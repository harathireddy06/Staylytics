import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000',
  timeout: 15000,
})

export const complaintApi = {
  create: (payload) => api.post('/complaints', payload, {
    headers: payload instanceof FormData ? { 'Content-Type': 'multipart/form-data' } : undefined,
  }),
  list: () => api.get('/complaints'),
  get: (id) => api.get(`/complaints/${id}`),
  track: (id) => api.get(`/complaints/${id}/track`),
  updateStatus: (id, status) => api.patch(`/complaints/${id}/status`, { status }),
  dna: () => api.get('/complaints/dna'),
  rootCause: () => api.get('/complaints/root-cause'),
}

export const dashboardApi = {
  summary: () => api.get('/dashboard/summary'),
  departmentPerformance: () => api.get('/dashboard/department-performance'),
  trends: () => api.get('/dashboard/trends'),
}

export const recoveryApi = {
  simulate: (payload) => api.post('/recovery/simulate', payload),
}

export default api
