import Modal from '@/admin/components/common/Modal'
import RoleBadge from '@/admin/components/common/RoleBadge'
import StatusBadge from '@/admin/components/common/StatusBadge'
import { AdminUser } from '@/admin/types/user'
import { formatDate } from '@/admin/utils/format'

export default function UserDetailsModal({ user, onClose }: { user: AdminUser; onClose: () => void }) {
  return (
    <Modal title="User Details" onClose={onClose} widthClass="max-w-2xl">
      <div className="space-y-4 text-sm">
        <div className="grid grid-cols-2 gap-4">
          <div className="min-w-0">
            <p className="text-slate-500">Email</p>
            <p className="text-slate-900 font-medium break-all">{user.email}</p>
          </div>
          <div className="min-w-0">
            <p className="text-slate-500">Created</p>
            <p className="text-slate-900 font-medium">{formatDate(user.created_at)}</p>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <p className="text-slate-500 mb-1">Role</p>
            <RoleBadge role={user.role} />
          </div>
          <div>
            <p className="text-slate-500 mb-1">Status</p>
            <StatusBadge active={user.is_active} />
          </div>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
            <p className="text-slate-500 text-xs">Limit</p>
            <p className="text-lg font-semibold text-slate-900">{user.comparison_limit}</p>
          </div>
          <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
            <p className="text-slate-500 text-xs">Used</p>
            <p className="text-lg font-semibold text-slate-900">{user.comparison_used}</p>
          </div>
          <div className="p-3 rounded-lg border border-slate-200 bg-slate-50">
            <p className="text-slate-500 text-xs">Remaining</p>
            <p className="text-lg font-semibold text-slate-900">{user.remaining_comparisons}</p>
          </div>
        </div>

        <div>
          <p className="text-slate-500">Full name</p>
          <p className="text-slate-900 font-medium">{user.full_name || 'N/A'}</p>
        </div>
      </div>
    </Modal>
  )
}
