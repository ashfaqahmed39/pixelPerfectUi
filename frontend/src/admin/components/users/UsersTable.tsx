import RoleBadge from '@/admin/components/common/RoleBadge'
import StatusBadge from '@/admin/components/common/StatusBadge'
import { AdminUser } from '@/admin/types/user'
import { formatDate } from '@/admin/utils/format'

interface UsersTableProps {
  users: AdminUser[]
  actionLoadingId?: string | null
  onView: (user: AdminUser) => void
  onEdit: (user: AdminUser) => void
  onPassword: (user: AdminUser) => void
  onLimit: (user: AdminUser) => void
  onToggleStatus: (user: AdminUser) => void
}

export default function UsersTable({
  users,
  actionLoadingId,
  onView,
  onEdit,
  onPassword,
  onLimit,
  onToggleStatus,
}: UsersTableProps) {
  return (
    <div className="card overflow-hidden">
      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="bg-slate-50 text-slate-600">
            <tr>
              <th className="px-4 py-3 text-left font-semibold">Email</th>
              <th className="px-4 py-3 text-left font-semibold">Role</th>
              <th className="px-4 py-3 text-left font-semibold">Status</th>
              <th className="px-4 py-3 text-left font-semibold">Limit</th>
              <th className="px-4 py-3 text-left font-semibold">Used</th>
              <th className="px-4 py-3 text-left font-semibold">Remaining</th>
              <th className="px-4 py-3 text-left font-semibold">Created</th>
              <th className="px-4 py-3 text-left font-semibold">Actions</th>
            </tr>
          </thead>
          <tbody>
            {users.map((user) => {
              const isLoading = actionLoadingId === user.id

              return (
                <tr key={user.id} className="border-t border-slate-100 hover:bg-slate-50/60">
                  <td className="px-4 py-3">
                    <p className="font-medium text-slate-900">{user.email}</p>
                    {user.full_name && <p className="text-xs text-slate-500">{user.full_name}</p>}
                  </td>
                  <td className="px-4 py-3"><RoleBadge role={user.role} /></td>
                  <td className="px-4 py-3"><StatusBadge active={user.is_active} /></td>
                  <td className="px-4 py-3 font-medium text-slate-900">{user.comparison_limit}</td>
                  <td className="px-4 py-3 font-medium text-slate-900">{user.comparison_used}</td>
                  <td className="px-4 py-3 font-medium text-slate-900">{user.remaining_comparisons}</td>
                  <td className="px-4 py-3 text-slate-700">{formatDate(user.created_at)}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-2">
                      <button type="button" className="btn-outline !px-2.5 !py-1.5" onClick={() => onView(user)}>
                        View
                      </button>
                      <button type="button" className="btn-outline !px-2.5 !py-1.5" onClick={() => onEdit(user)}>
                        Edit
                      </button>
                      <button type="button" className="btn-outline !px-2.5 !py-1.5" onClick={() => onPassword(user)}>
                        Password
                      </button>
                      <button type="button" className="btn-outline !px-2.5 !py-1.5" onClick={() => onLimit(user)}>
                        Limit
                      </button>
                      <button
                        type="button"
                        className={`btn !px-2.5 !py-1.5 text-white ${user.is_active ? 'bg-rose-500 hover:bg-rose-600' : 'bg-emerald-500 hover:bg-emerald-600'}`}
                        disabled={isLoading}
                        onClick={() => onToggleStatus(user)}
                      >
                        {isLoading ? 'Working...' : user.is_active ? 'Deactivate' : 'Activate'}
                      </button>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
