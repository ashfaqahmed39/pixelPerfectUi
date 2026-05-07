export default function StatusBadge({ active }: { active: boolean }) {
  const className = active
    ? 'bg-emerald-100 text-emerald-700 border-emerald-200'
    : 'bg-rose-100 text-rose-700 border-rose-200'

  return (
    <span className={`inline-flex px-2.5 py-1 rounded-full border text-xs font-semibold ${className}`}>
      {active ? 'Active' : 'Inactive'}
    </span>
  )
}
