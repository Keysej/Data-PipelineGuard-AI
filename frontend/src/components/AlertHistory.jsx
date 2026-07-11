// Sent alerts table: recipient, subject, timestamp, delivery status.
import { formatDateTime, formatRelativeTime } from '../lib/format'
import { ALERT_STATUS_META } from '../lib/status'

function AlertHistory({ alerts }) {
  if (alerts.length === 0) {
    return (
      <div className="rounded-lg border border-gray-800 bg-gray-900 p-8 text-center text-sm text-gray-500">
        No alerts sent yet.
      </div>
    )
  }

  return (
    <div className="overflow-hidden rounded-lg border border-gray-800 bg-gray-900">
      <table className="w-full text-left text-sm">
        <thead className="text-xs uppercase tracking-wide text-gray-500">
          <tr>
            <th className="px-4 py-3 font-medium">Recipient</th>
            <th className="px-4 py-3 font-medium">Subject</th>
            <th className="px-4 py-3 font-medium">Sent</th>
            <th className="px-4 py-3 font-medium">Status</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-800">
          {alerts.map((alert) => {
            const meta = ALERT_STATUS_META[alert.status] ?? ALERT_STATUS_META.failed
            return (
              <tr key={alert.id} className="hover:bg-gray-800/40">
                <td className="px-4 py-3 text-gray-300">{alert.recipient_email || '—'}</td>
                <td className="px-4 py-3 text-gray-300">{alert.subject}</td>
                <td className="px-4 py-3 text-gray-400" title={formatDateTime(alert.sent_at)}>
                  {formatRelativeTime(alert.sent_at)}
                </td>
                <td className="px-4 py-3">
                  <span
                    className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${meta.badge}`}
                  >
                    {meta.label}
                  </span>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

export default AlertHistory
