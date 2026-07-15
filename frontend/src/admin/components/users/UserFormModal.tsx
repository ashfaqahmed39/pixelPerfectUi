import { FormEvent, useEffect, useState } from 'react'
import { ChevronDown } from 'lucide-react'
import Modal from '@/admin/components/common/Modal'
import { UserRole } from '@/admin/types/auth'
import { AdminUser, CreateUserPayload, UpdateUserPayload } from '@/admin/types/user'

interface UserFormModalProps {
  mode: 'create' | 'edit'
  user?: AdminUser | null
  loading?: boolean
  onClose: () => void
  onSubmit: (payload: CreateUserPayload | UpdateUserPayload) => Promise<void>
}

export default function UserFormModal({ mode, user, loading = false, onClose, onSubmit }: UserFormModalProps) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [role, setRole] = useState<UserRole>('user')
  const [isActive, setIsActive] = useState(true)
  const [comparisonLimit, setComparisonLimit] = useState(100)
  const [comparisonUsed, setComparisonUsed] = useState(0)

  useEffect(() => {
    if (mode === 'edit' && user) {
      setEmail(user.email)
      setFullName(user.full_name || '')
      setRole(user.role)
      setIsActive(user.is_active)
      setComparisonLimit(user.comparison_limit)
      setComparisonUsed(user.comparison_used)
    }
  }, [mode, user])

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (comparisonLimit < 0 || comparisonUsed < 0) {
      return
    }

    if (mode === 'create') {
      await onSubmit({
        email: email.trim(),
        password,
        full_name: fullName.trim() || null,
        role,
        is_active: isActive,
        comparison_limit: comparisonLimit,
      })
      return
    }

    await onSubmit({
      full_name: fullName.trim() || null,
      role,
      is_active: isActive,
      comparison_limit: comparisonLimit,
      comparison_used: comparisonUsed,
    })
  }

  return (
    <Modal title={mode === 'create' ? 'Create User' : 'Edit User'} onClose={onClose}>
      <form onSubmit={handleSubmit} className="space-y-4">
        {mode === 'create' && (
          <>
            <div>
              <label className="text-sm font-medium text-slate-700 mb-1 block">Email</label>
              <input type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div>
              <label className="text-sm font-medium text-slate-700 mb-1 block">Password</label>
              <input
                type="password"
                className="input"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                minLength={6}
                required
              />
            </div>
          </>
        )}

        {mode === 'edit' && (
          <div>
            <label className="text-sm font-medium text-slate-700 mb-1 block">Email</label>
            <input type="email" className="input bg-slate-50" value={email} disabled />
          </div>
        )}

        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">Full name</label>
          <input type="text" className="input" value={fullName} onChange={(e) => setFullName(e.target.value)} />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="text-sm font-medium text-slate-700 mb-1 block">Role</label>
            <div className="relative">
              <select className="select-field" value={role} onChange={(e) => setRole(e.target.value as UserRole)}>
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
              <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500" />
            </div>
          </div>
          <div>
            <label className="text-sm font-medium text-slate-700 mb-1 block">Comparison limit</label>
            <input
              type="number"
              min={0}
              className="input"
              value={comparisonLimit}
              onChange={(e) => setComparisonLimit(Number(e.target.value || 0))}
              required
            />
          </div>
        </div>

        {mode === 'edit' && (
          <div>
            <label className="text-sm font-medium text-slate-700 mb-1 block">Comparison used</label>
            <input
              type="number"
              min={0}
              className="input"
              value={comparisonUsed}
              onChange={(e) => setComparisonUsed(Number(e.target.value || 0))}
              required
            />
          </div>
        )}

        <label className="inline-flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} className="w-4 h-4" />
          Active account
        </label>

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-outline" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? 'Saving...' : mode === 'create' ? 'Create User' : 'Save Changes'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
