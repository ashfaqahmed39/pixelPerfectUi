import { FormEvent, useState } from 'react'
import Modal from '@/admin/components/common/Modal'
import { AdminUser } from '@/admin/types/user'

interface PasswordModalProps {
  user: AdminUser
  loading?: boolean
  onClose: () => void
  onSubmit: (newPassword: string) => Promise<void>
}

export default function PasswordModal({ user, loading = false, onClose, onSubmit }: PasswordModalProps) {
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')

    if (password.length < 6) {
      setError('Password must be at least 6 characters.')
      return
    }

    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    await onSubmit(password)
  }

  return (
    <Modal title="Change Password" onClose={onClose} widthClass="max-w-md">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">User</label>
          <input className="input bg-slate-50" value={user.email} disabled />
        </div>

        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">New password</label>
          <input type="password" className="input" value={password} onChange={(e) => setPassword(e.target.value)} minLength={6} required />
        </div>

        <div>
          <label className="text-sm font-medium text-slate-700 mb-1 block">Confirm password</label>
          <input type="password" className="input" value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} minLength={6} required />
        </div>

        {error && <p className="text-sm text-rose-600">{error}</p>}

        <div className="flex justify-end gap-2 pt-2">
          <button type="button" className="btn-outline" onClick={onClose}>
            Cancel
          </button>
          <button type="submit" className="btn-primary" disabled={loading}>
            {loading ? 'Updating...' : 'Update Password'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
