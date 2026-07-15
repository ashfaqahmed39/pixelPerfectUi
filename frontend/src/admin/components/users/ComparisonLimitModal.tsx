import { FormEvent, useState } from 'react'
import Modal from '@/admin/components/common/Modal'
import { AdminUser } from '@/admin/types/user'

interface ComparisonLimitModalProps {
  user: AdminUser
  loading?: boolean
  onClose: () => void
  onSubmit: (limit: number) => Promise<void>
}

export default function ComparisonLimitModal({ user, loading = false, onClose, onSubmit }: ComparisonLimitModalProps) {
  const [limit, setLimit] = useState(user.comparison_limit)

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (limit < 0) return
    await onSubmit(limit)
  }

  return (
    <Modal title="Update Comparison Limit" onClose={onClose} widthClass="max-w-md">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">User</label>
          <input className="input bg-slate-50" value={user.email} disabled />
        </div>

        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">Comparison limit</label>
          <input
            type="number"
            min={0}
            required
            className="input"
            value={limit}
            onChange={(e) => setLimit(Number(e.target.value || 0))}
          />
          <p className="text-xs text-slate-500 mt-1">Used: {user.comparison_used} | Remaining: {Math.max(limit - user.comparison_used, 0)}</p>
        </div>

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-outline" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? 'Updating...' : 'Update Limit'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
