// A single pipeline's status, last run time, and success rate.
import { formatRelativeTime } from '../lib/format'
import { PIPELINE_STATUS_META } from '../lib/status'

function PipelineCard({ pipeline }) {
  const meta = PIPELINE_STATUS_META[pipeline.status] ?? PIPELINE_STATUS_META.running

  return (
    <div className="flex flex-col gap-4 rounded-lg border border-gray-800 bg-gray-900 p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="truncate font-medium text-gray-100">{pipeline.name}</h3>
          {pipeline.description && (
            <p className="mt-1 line-clamp-2 text-xs text-gray-500">{pipeline.description}</p>
          )}
        </div>
        <span
          className={`inline-flex flex-none items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ${meta.badge}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${meta.dot}`} />
          {meta.label}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-4 border-t border-gray-800 pt-3">
        <div>
          <p className="text-xs text-gray-500">Last run</p>
          <p className="mt-0.5 text-sm text-gray-200">{formatRelativeTime(pipeline.last_run_at)}</p>
        </div>
        <div>
          <p className="text-xs text-gray-500">Success rate</p>
          <p className="mt-0.5 text-sm tabular-nums text-gray-200">
            {pipeline.success_rate == null ? '—' : `${pipeline.success_rate}%`}
          </p>
        </div>
      </div>
    </div>
  )
}

export default PipelineCard
