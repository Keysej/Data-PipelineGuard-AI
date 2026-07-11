// Top-level dashboard layout: summary stat bar + pipeline grid + failure log
// + alert history. Owns all data-fetching and polls the API so the view
// stays live as the simulator produces new runs.
import { useEffect, useState } from 'react'
import { formatCompactNumber } from '../lib/format'
import AlertHistory from './AlertHistory'
import FailureLog from './FailureLog'
import PipelineCard from './PipelineCard'

// Nullish coalescing (not ||): the production build intentionally sets this
// to "" so requests go to the same origin the app is served from - an empty
// string is a valid, meaningful value here, not something to fall back past.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'
const POLL_INTERVAL_MS = 5000

async function fetchJSON(path) {
  const res = await fetch(`${API_BASE_URL}${path}`)
  if (!res.ok) {
    throw new Error(`${path} responded with ${res.status}`)
  }
  return res.json()
}

function StatTile({ label, value }) {
  return (
    <div className="rounded-lg border border-gray-800 bg-gray-900 px-5 py-4">
      <p className="text-xs text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-gray-100">{value}</p>
    </div>
  )
}

function SectionHeading({ children }) {
  return <h2 className="mb-3 text-xs font-semibold uppercase tracking-wide text-gray-500">{children}</h2>
}

function Dashboard() {
  const [pipelines, setPipelines] = useState([])
  const [failures, setFailures] = useState([])
  const [alerts, setAlerts] = useState([])
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let cancelled = false

    async function loadData() {
      try {
        const [pipelinesData, failuresData, alertsData, summaryData] = await Promise.all([
          fetchJSON('/pipelines'),
          fetchJSON('/failures?limit=15'),
          fetchJSON('/alerts?limit=15'),
          fetchJSON('/dashboard/summary'),
        ])
        if (cancelled) return
        setPipelines(pipelinesData)
        setFailures(failuresData)
        setAlerts(alertsData)
        setSummary(summaryData)
        setError(null)
      } catch (err) {
        if (!cancelled) setError(err.message)
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    loadData()
    const interval = setInterval(loadData, POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      clearInterval(interval)
    }
  }, [])

  if (loading) {
    return <div className="flex min-h-screen items-center justify-center text-gray-500">Loading PipelineGuard…</div>
  }

  return (
    <div className="min-h-screen bg-gray-950 px-6 py-8 text-gray-100">
      <header className="mb-8">
        <h1 className="text-xl font-semibold">PipelineGuard</h1>
        <p className="text-sm text-gray-500">Real-time data pipeline monitoring</p>
      </header>

      {error && (
        <div className="mb-6 rounded-lg border border-red-900/50 bg-red-950/40 px-4 py-3 text-sm text-red-300">
          Couldn&apos;t reach the PipelineGuard API: {error}
        </div>
      )}

      <section className="mb-10 grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatTile label="Pipelines monitored" value={summary?.total_pipelines ?? '—'} />
        <StatTile label="Runs today" value={formatCompactNumber(summary?.runs_today)} />
        <StatTile
          label="Failure rate today"
          value={summary?.failure_rate_today != null ? `${summary.failure_rate_today}%` : '—'}
        />
        <StatTile label="Alerts sent today" value={summary?.alerts_sent_today ?? '—'} />
      </section>

      <section className="mb-10">
        <SectionHeading>Pipelines</SectionHeading>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {pipelines.map((pipeline) => (
            <PipelineCard key={pipeline.id} pipeline={pipeline} />
          ))}
        </div>
      </section>

      <section className="mb-10">
        <SectionHeading>Recent failures</SectionHeading>
        <FailureLog failures={failures} />
      </section>

      <section>
        <SectionHeading>Alert history</SectionHeading>
        <AlertHistory alerts={alerts} />
      </section>
    </div>
  )
}

export default Dashboard
