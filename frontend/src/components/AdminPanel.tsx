import { FormEvent, useEffect, useMemo, useState } from 'react'
import axios from 'axios'
import { Link } from 'react-router-dom'
import { ShieldCheck, UserPlus, RefreshCw, KeyRound, PencilLine } from 'lucide-react'
import { toast } from 'react-toastify'

type UserRole = 'admin' | 'user'

interface AdminUser {
  id: string
  email: string
  full_name?: string
  role: UserRole
  is_active: boolean
  comparison_limit: number
  comparison_used: number
  remaining_comparisons: number
  created_at?: string
}

interface UserListResponse {
  items: AdminUser[]
  total: number
}

interface CreateUserFormState {
  email: string
  password: string
  full_name: string
  role: UserRole
  is_active: boolean
  comparison_limit: number
}

interface EditUserFormState {
  id: string
  full_name: string
  role: UserRole
  is_active: boolean
  comparison_limit: number
  comparison_used: number
}

interface PasswordFormState {
  user_id: string
  email: string
  new_password: string
}

const DEFAULT_CREATE_FORM: CreateUserFormState = {
  email: '',
  password: '',
  full_name: '',
  role: 'user',
  is_active: true,
  comparison_limit: 100,
}

export default function AdminPanel() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [totalUsers, setTotalUsers] = useState(0)
  const [loading, setLoading] = useState(true)
  const [createUserForm, setCreateUserForm] = useState<CreateUserFormState>(DEFAULT_CREATE_FORM)
  const [isCreatingUser, setIsCreatingUser] = useState(false)
  const [editForm, setEditForm] = useState<EditUserFormState | null>(null)
  const [passwordForm, setPasswordForm] = useState<PasswordFormState | null>(null)
  const [updatingUserId, setUpdatingUserId] = useState<string | null>(null)

  const activeUsers = useMemo(() => users.filter((user) => user.is_active).length, [users])

  const loadUsers = async () => {
    setLoading(true)
    try {
      const response = await axios.get<UserListResponse>('/api/v1/admin/users')
      setUsers(response.data.items)
      setTotalUsers(response.data.total)
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to load users')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadUsers()
  }, [])

  const handleCreateUser = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()

    if (!createUserForm.email.trim() || !createUserForm.password.trim()) {
      toast.error('Email and password are required')
      return
    }

    if (createUserForm.password.length < 6) {
      toast.error('Password must be at least 6 characters')
      return
    }

    if (createUserForm.comparison_limit < 0) {
      toast.error('Comparison limit cannot be negative')
      return
    }

    setIsCreatingUser(true)
    try {
      await axios.post('/api/v1/admin/users', {
        email: createUserForm.email,
        password: createUserForm.password,
        full_name: createUserForm.full_name || null,
        role: createUserForm.role,
        is_active: createUserForm.is_active,
        comparison_limit: createUserForm.comparison_limit,
      })
      toast.success('User created successfully')
      setCreateUserForm(DEFAULT_CREATE_FORM)
      await loadUsers()
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to create user')
    } finally {
      setIsCreatingUser(false)
    }
  }

  const handleToggleUserStatus = async (user: AdminUser) => {
    setUpdatingUserId(user.id)
    try {
      await axios.patch(`/api/v1/admin/users/${user.id}/status`, {
        is_active: !user.is_active,
      })
      toast.success(`User ${!user.is_active ? 'activated' : 'deactivated'}`)
      await loadUsers()
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to update status')
    } finally {
      setUpdatingUserId(null)
    }
  }

  const handleSaveUserDetails = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!editForm) return

    if (editForm.comparison_limit < 0 || editForm.comparison_used < 0) {
      toast.error('Comparison values cannot be negative')
      return
    }

    setUpdatingUserId(editForm.id)
    try {
      await axios.put(`/api/v1/admin/users/${editForm.id}`, {
        full_name: editForm.full_name || null,
        role: editForm.role,
        is_active: editForm.is_active,
        comparison_limit: editForm.comparison_limit,
        comparison_used: editForm.comparison_used,
      })
      toast.success('User updated successfully')
      setEditForm(null)
      await loadUsers()
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to update user')
    } finally {
      setUpdatingUserId(null)
    }
  }

  const handleUpdatePassword = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!passwordForm) return

    if (passwordForm.new_password.length < 6) {
      toast.error('Password must be at least 6 characters')
      return
    }

    setUpdatingUserId(passwordForm.user_id)
    try {
      await axios.put(`/api/v1/admin/users/${passwordForm.user_id}/password`, {
        new_password: passwordForm.new_password,
      })
      toast.success('Password updated successfully')
      setPasswordForm(null)
    } catch (error: any) {
      toast.error(error?.response?.data?.detail || 'Failed to update password')
    } finally {
      setUpdatingUserId(null)
    }
  }

  return (
    <div className="max-w-7xl mx-auto space-y-6">
      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold text-gray-900 flex items-center gap-2">
              <ShieldCheck className="w-6 h-6 text-primary-600" />
              Admin Panel
            </h1>
            <p className="text-sm text-gray-600 mt-1">Manage users, activation status, and comparison quotas.</p>
          </div>
          <div className="flex items-center gap-2">
            <Link to="/compare" className="px-4 py-2 rounded-lg border border-gray-200 text-sm font-medium text-gray-700 hover:bg-gray-50">
              Back to Compare
            </Link>
            <button
              type="button"
              onClick={() => void loadUsers()}
              className="px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white text-sm font-medium flex items-center gap-2"
            >
              <RefreshCw className="w-4 h-4" />
              Refresh
            </button>
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mt-5">
          <div className="rounded-xl border border-blue-100 bg-blue-50 px-4 py-3">
            <p className="text-xs text-blue-700">Total users</p>
            <p className="text-2xl font-semibold text-blue-900">{totalUsers}</p>
          </div>
          <div className="rounded-xl border border-emerald-100 bg-emerald-50 px-4 py-3">
            <p className="text-xs text-emerald-700">Active users</p>
            <p className="text-2xl font-semibold text-emerald-900">{activeUsers}</p>
          </div>
          <div className="rounded-xl border border-amber-100 bg-amber-50 px-4 py-3">
            <p className="text-xs text-amber-700">Inactive users</p>
            <p className="text-2xl font-semibold text-amber-900">{Math.max(totalUsers - activeUsers, 0)}</p>
          </div>
        </div>
      </section>

      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm p-6">
        <h2 className="text-lg font-semibold text-gray-900 flex items-center gap-2 mb-4">
          <UserPlus className="w-5 h-5 text-primary-600" />
          Create User
        </h2>
        <form onSubmit={handleCreateUser} className="grid grid-cols-1 md:grid-cols-6 gap-3">
          <input
            type="email"
            placeholder="Email"
            value={createUserForm.email}
            onChange={(event) => setCreateUserForm((prev) => ({ ...prev, email: event.target.value }))}
            className="md:col-span-2 px-3 py-2 rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary-200"
            required
          />
          <input
            type="password"
            placeholder="Password"
            value={createUserForm.password}
            onChange={(event) => setCreateUserForm((prev) => ({ ...prev, password: event.target.value }))}
            className="px-3 py-2 rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary-200"
            required
            minLength={6}
          />
          <input
            type="text"
            placeholder="Full name"
            value={createUserForm.full_name}
            onChange={(event) => setCreateUserForm((prev) => ({ ...prev, full_name: event.target.value }))}
            className="px-3 py-2 rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary-200"
          />
          <select
            value={createUserForm.role}
            onChange={(event) => setCreateUserForm((prev) => ({ ...prev, role: event.target.value as UserRole }))}
            className="px-3 py-2 rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary-200"
          >
            <option value="user">User</option>
            <option value="admin">Admin</option>
          </select>
          <input
            type="number"
            min={0}
            value={createUserForm.comparison_limit}
            onChange={(event) => setCreateUserForm((prev) => ({ ...prev, comparison_limit: Number(event.target.value || 0) }))}
            className="px-3 py-2 rounded-lg border border-gray-300 focus:outline-none focus:ring-2 focus:ring-primary-200"
            title="Comparison limit"
          />
          <label className="md:col-span-2 inline-flex items-center gap-2 text-sm text-gray-700">
            <input
              type="checkbox"
              checked={createUserForm.is_active}
              onChange={(event) => setCreateUserForm((prev) => ({ ...prev, is_active: event.target.checked }))}
              className="w-4 h-4"
            />
            Active account
          </label>
          <button
            type="submit"
            disabled={isCreatingUser}
            className="md:col-span-2 px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white font-medium disabled:opacity-60"
          >
            {isCreatingUser ? 'Creating...' : 'Create User'}
          </button>
        </form>
      </section>

      <section className="bg-white rounded-2xl border border-gray-200 shadow-sm overflow-hidden">
        <div className="px-6 py-4 border-b border-gray-100">
          <h2 className="text-lg font-semibold text-gray-900">Users</h2>
        </div>
        {loading ? (
          <div className="px-6 py-10 text-center text-gray-500">Loading users...</div>
        ) : users.length === 0 ? (
          <div className="px-6 py-10 text-center text-gray-500">No users found.</div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-gray-600">
                <tr>
                  <th className="text-left px-4 py-3 font-medium">Email</th>
                  <th className="text-left px-4 py-3 font-medium">Role</th>
                  <th className="text-left px-4 py-3 font-medium">Status</th>
                  <th className="text-left px-4 py-3 font-medium">Limit</th>
                  <th className="text-left px-4 py-3 font-medium">Used</th>
                  <th className="text-left px-4 py-3 font-medium">Remaining</th>
                  <th className="text-left px-4 py-3 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <tr key={user.id} className="border-t border-gray-100">
                    <td className="px-4 py-3">
                      <p className="font-medium text-gray-900">{user.email}</p>
                      {user.full_name && <p className="text-xs text-gray-500">{user.full_name}</p>}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex px-2 py-1 rounded-full text-xs font-medium ${user.role === 'admin' ? 'bg-purple-100 text-purple-700' : 'bg-gray-100 text-gray-700'}`}>
                        {user.role}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex px-2 py-1 rounded-full text-xs font-medium ${user.is_active ? 'bg-emerald-100 text-emerald-700' : 'bg-rose-100 text-rose-700'}`}>
                        {user.is_active ? 'Active' : 'Inactive'}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-medium text-gray-900">{user.comparison_limit}</td>
                    <td className="px-4 py-3 font-medium text-gray-900">{user.comparison_used}</td>
                    <td className="px-4 py-3 font-medium text-gray-900">{user.remaining_comparisons}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setEditForm({
                              id: user.id,
                              full_name: user.full_name || '',
                              role: user.role,
                              is_active: user.is_active,
                              comparison_limit: user.comparison_limit,
                              comparison_used: user.comparison_used,
                            })
                          }}
                          className="px-3 py-1.5 rounded-lg border border-gray-200 text-gray-700 hover:bg-gray-50 flex items-center gap-1"
                        >
                          <PencilLine className="w-3.5 h-3.5" />
                          Edit
                        </button>
                        <button
                          type="button"
                          onClick={() => setPasswordForm({ user_id: user.id, email: user.email, new_password: '' })}
                          className="px-3 py-1.5 rounded-lg border border-gray-200 text-gray-700 hover:bg-gray-50 flex items-center gap-1"
                        >
                          <KeyRound className="w-3.5 h-3.5" />
                          Password
                        </button>
                        <button
                          type="button"
                          disabled={updatingUserId === user.id}
                          onClick={() => void handleToggleUserStatus(user)}
                          className={`px-3 py-1.5 rounded-lg text-white ${user.is_active ? 'bg-rose-500 hover:bg-rose-600' : 'bg-emerald-500 hover:bg-emerald-600'} disabled:opacity-60`}
                        >
                          {user.is_active ? 'Deactivate' : 'Activate'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {editForm && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <form onSubmit={handleSaveUserDetails} className="w-full max-w-lg bg-white rounded-2xl border border-gray-200 shadow-xl p-6 space-y-4">
            <h3 className="text-lg font-semibold text-gray-900">Edit User</h3>
            <input
              type="text"
              placeholder="Full name"
              value={editForm.full_name}
              onChange={(event) => setEditForm((prev) => (prev ? { ...prev, full_name: event.target.value } : prev))}
              className="w-full px-3 py-2 rounded-lg border border-gray-300"
            />
            <div className="grid grid-cols-2 gap-3">
              <select
                value={editForm.role}
                onChange={(event) => setEditForm((prev) => (prev ? { ...prev, role: event.target.value as UserRole } : prev))}
                className="px-3 py-2 rounded-lg border border-gray-300"
              >
                <option value="user">User</option>
                <option value="admin">Admin</option>
              </select>
              <label className="inline-flex items-center gap-2 text-sm text-gray-700">
                <input
                  type="checkbox"
                  checked={editForm.is_active}
                  onChange={(event) => setEditForm((prev) => (prev ? { ...prev, is_active: event.target.checked } : prev))}
                  className="w-4 h-4"
                />
                Active
              </label>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <input
                type="number"
                min={0}
                value={editForm.comparison_limit}
                onChange={(event) => setEditForm((prev) => (prev ? { ...prev, comparison_limit: Number(event.target.value || 0) } : prev))}
                className="px-3 py-2 rounded-lg border border-gray-300"
                placeholder="Comparison limit"
              />
              <input
                type="number"
                min={0}
                value={editForm.comparison_used}
                onChange={(event) => setEditForm((prev) => (prev ? { ...prev, comparison_used: Number(event.target.value || 0) } : prev))}
                className="px-3 py-2 rounded-lg border border-gray-300"
                placeholder="Comparison used"
              />
            </div>
            <div className="flex items-center justify-end gap-2">
              <button type="button" onClick={() => setEditForm(null)} className="px-4 py-2 rounded-lg border border-gray-300 text-gray-700">Cancel</button>
              <button type="submit" disabled={updatingUserId === editForm.id} className="px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white disabled:opacity-60">
                Save Changes
              </button>
            </div>
          </form>
        </div>
      )}

      {passwordForm && (
        <div className="fixed inset-0 bg-black/40 backdrop-blur-sm flex items-center justify-center z-50 p-4">
          <form onSubmit={handleUpdatePassword} className="w-full max-w-md bg-white rounded-2xl border border-gray-200 shadow-xl p-6 space-y-4">
            <h3 className="text-lg font-semibold text-gray-900">Update Password</h3>
            <p className="text-sm text-gray-600">{passwordForm.email}</p>
            <input
              type="password"
              value={passwordForm.new_password}
              onChange={(event) => setPasswordForm((prev) => (prev ? { ...prev, new_password: event.target.value } : prev))}
              placeholder="New password"
              minLength={6}
              required
              className="w-full px-3 py-2 rounded-lg border border-gray-300"
            />
            <div className="flex items-center justify-end gap-2">
              <button type="button" onClick={() => setPasswordForm(null)} className="px-4 py-2 rounded-lg border border-gray-300 text-gray-700">Cancel</button>
              <button type="submit" disabled={updatingUserId === passwordForm.user_id} className="px-4 py-2 rounded-lg bg-primary-600 hover:bg-primary-700 text-white disabled:opacity-60">
                Update Password
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}
