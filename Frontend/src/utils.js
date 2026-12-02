export function asArray(value) {
  if (Array.isArray(value)) return value
  if (!value || typeof value !== 'object') return []
  return value.items || value.data || value.results || value.complaints || value.patterns || value.departments || []
}

export function dataOf(response) {
  return response?.data?.data ?? response?.data ?? {}
}

export function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString()
}

export function getErrorMessage(error) {
  return error?.response?.data?.detail || error?.message || 'Unable to connect to the backend.'
}
