import { ReactNode } from 'react'

export default function StatCard({
  label,
  value,
  icon,
  hint,
}: {
  label: string
  value: string | number
  icon: ReactNode
  hint?: string
}) {
  return (
    <div className="card p-4">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p>
          <p className="text-2xl font-bold text-slate-900 mt-1">{value}</p>
          {hint && <p className="text-xs text-slate-500 mt-1">{hint}</p>}
        </div>
        <div className="p-2 rounded-lg bg-primary-50 text-primary-600">{icon}</div>
      </div>
    </div>
  )
}
