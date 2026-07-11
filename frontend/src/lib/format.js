// Small formatting helpers shared across dashboard components.

export function formatRelativeTime(isoString) {
  if (!isoString) return 'never'
  const diffSec = Math.round((Date.now() - new Date(isoString).getTime()) / 1000)
  if (diffSec < 5) return 'just now'
  if (diffSec < 60) return `${diffSec}s ago`
  const diffMin = Math.round(diffSec / 60)
  if (diffMin < 60) return `${diffMin}m ago`
  const diffHour = Math.round(diffMin / 60)
  if (diffHour < 24) return `${diffHour}h ago`
  const diffDay = Math.round(diffHour / 24)
  return `${diffDay}d ago`
}

export function formatDateTime(isoString) {
  return new Date(isoString).toLocaleString()
}

// Auto-compact large counts (1,284 stays exact; 12,900 becomes 12.9K).
export function formatCompactNumber(n) {
  if (n == null) return '—'
  if (n < 10000) return n.toLocaleString()
  return new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 }).format(n)
}
