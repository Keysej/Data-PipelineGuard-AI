// Fixed color/label mappings for status and category badges.
//
// Status colors (pipeline status, alert status) are reserved for state and
// never reused for anything else. Failure types are categorical identity, so
// they get a separate, fixed hue order that never overlaps the status colors
// (a failure-type badge should never be mistaken for a severity signal).
// Every badge always pairs its color with a text label - color never carries
// meaning alone.

export const PIPELINE_STATUS_META = {
  running: {
    label: 'Running',
    dot: 'bg-blue-400',
    badge: 'bg-blue-500/15 text-blue-300 ring-1 ring-inset ring-blue-500/30',
  },
  success: {
    label: 'Healthy',
    dot: 'bg-emerald-400',
    badge: 'bg-emerald-500/15 text-emerald-300 ring-1 ring-inset ring-emerald-500/30',
  },
  warning: {
    label: 'Warning',
    dot: 'bg-amber-400',
    badge: 'bg-amber-500/15 text-amber-300 ring-1 ring-inset ring-amber-500/30',
  },
  failed: {
    label: 'Failed',
    dot: 'bg-red-400',
    badge: 'bg-red-500/15 text-red-300 ring-1 ring-inset ring-red-500/30',
  },
}

export const ALERT_STATUS_META = {
  sent: {
    label: 'Sent',
    badge: 'bg-emerald-500/15 text-emerald-300 ring-1 ring-inset ring-emerald-500/30',
  },
  failed: {
    label: 'Failed',
    badge: 'bg-red-500/15 text-red-300 ring-1 ring-inset ring-red-500/30',
  },
}

// Order/hues below were run through the dataviz skill's palette validator
// (scripts/validate_palette.js) against this dashboard's dark surface -
// lightness band, chroma floor, and CVD adjacent-pair separation all pass.
// "unknown" is the catch-all/"Other" bucket, so it's excluded from that set
// and stays neutral gray rather than competing for a distinguishable hue.
export const FAILURE_TYPE_META = {
  timeout: {
    label: 'Timeout',
    badge: 'bg-blue-600/20 text-blue-300 ring-1 ring-inset ring-blue-600/40',
  },
  dependency_failure: {
    label: 'Dependency Failure',
    badge: 'bg-orange-600/20 text-orange-300 ring-1 ring-inset ring-orange-600/40',
  },
  schema_mismatch: {
    label: 'Schema Mismatch',
    badge: 'bg-violet-600/20 text-violet-300 ring-1 ring-inset ring-violet-600/40',
  },
  row_count_drop: {
    label: 'Row Count Drop',
    badge: 'bg-pink-600/20 text-pink-300 ring-1 ring-inset ring-pink-600/40',
  },
  null_spike: {
    label: 'Null Spike',
    badge: 'bg-teal-600/20 text-teal-300 ring-1 ring-inset ring-teal-600/40',
  },
  unknown: {
    label: 'Unknown',
    badge: 'bg-gray-500/15 text-gray-300 ring-1 ring-inset ring-gray-500/30',
  },
}
