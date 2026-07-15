import { UserRole } from '@/admin/types/auth'

export default function RoleBadge({ role }: { role: UserRole }) {
  const className =
    role === 'admin'
      ? 'bg-purple-100 text-purple-700 border-purple-200'
      : 'bg-slate-100 text-slate-700 border-slate-200'

  return <span className={`inline-flex px-2.5 py-1 rounded-full border text-xs font-semibold uppercase ${className}`}>{role}</span>
}
