// Recent failures table; each row expands inline to show the AI diagnosis
// and ranked fix recommendations.
import { Fragment, useState } from 'react'
import { formatDateTime, formatRelativeTime } from '../lib/format'
import { FAILURE_TYPE_META } from '../lib/status'

function FailureLog({ failures }) {
  const [expandedIds, setExpandedIds] = useState(() => new Set())

  function toggleExpand(id) {
    setExpandedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  if (failures.length === 0) {
    return (
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-8 text-center text-sm text-gray-500">
        No failures recorded yet.
      </div>
    )
  }

  return (
    <div className="overflow-hidden rounded-lg border border-gray-800 bg-gray-900">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase tracking-wide text-gray-500">
          <tr>
            <th className="px-4 py-3 font-medium">Pipeline</th>
            <th className="px-4 py-3 font-medium">Failure type</th>
            <th className="px-4 py-3 font-medium">Occurred</th>
            <th className="px-4 py-3 font-medium text-right">Diagnosis</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-800">
          {failures.map((failure) => {
            const meta = FAILURE_TYPE_META[failure.failure_type] ?? FAILURE_TYPE_META.unknown
            const isExpanded = expandedIds.has(failure.id)

            return (
              <Fragment key={failure.id}>
                <tr className="hover:bg-gray-800/40">
                  <td className="px-4 py-3 text-gray-200">{failure.pipeline_name}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${meta.badge}`}
                    >
                      {meta.label}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-gray-400" title={formatDateTime(failure.created_at)}>
                    {formatRelativeTime(failure.created_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    <button
                      type="button"
                      onClick={() => toggleExpand(failure.id)}
                      className="text-xs font-medium text-blue-400 hover:text-blue-300"
                    >
                      {isExpanded ? 'Hide' : 'View'}
                    </button>
                  </td>
                </tr>
                {isExpanded && (
                  <tr className="bg-gray-950/60">
                    <td colSpan={4} className="px-4 py-4">
                      <p className="text-xs font-medium uppercase tracking-wide text-gray-500">Diagnosis</p>
                      <p className="mt-1 text-sm text-gray-300">
                        {failure.ai_diagnosis ?? 'Diagnosis pending.'}
                      </p>

                      {failure.ai_fix_recommendations.length > 0 && (
                        <>
                          <p className="mt-4 text-xs font-medium uppercase tracking-wide text-gray-500">
                            Recommended fixes
                          </p>
                          <ol className="mt-2 space-y-2">
                            {failure.ai_fix_recommendations.map((rec) => (
                              <li key={rec.rank} className="flex gap-3 text-sm">
                                <span className="mt-0.5 flex h-5 w-5 flex-none items-center justify-center rounded-full bg-gray-800 text-xs font-medium text-gray-300">
                                  {rec.rank}
                                </span>
                                <div>
                                  <p className="text-gray-200">{rec.action}</p>
                                  <p className="text-xs text-gray-500">{rec.reasoning}</p>
                                </div>
                              </li>
                            ))}
                          </ol>
                        </>
                      )}
                    </td>
                  </tr>
                )}
              </Fragment>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export default FailureLog
