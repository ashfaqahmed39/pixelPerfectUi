import { useEffect, useMemo, useState } from 'react'
import { Plus, Search } from 'lucide-react'
import { toast } from 'react-toastify'
import AppLayout from '@/components/layout/AppLayout'
import EmptyState from '@/components/common/EmptyState'
import ErrorState from '@/components/common/ErrorState'
import Pagination from '@/components/common/Pagination'
import ComparisonLimitModal from '@/components/users/ComparisonLimitModal'
import PasswordModal from '@/components/users/PasswordModal'
import UserDetailsModal from '@/components/users/UserDetailsModal'
import UserFormModal from '@/components/users/UserFormModal'
import UsersTable from '@/components/users/UsersTable'
import { adminUserService } from '@/services/adminUserService'
import { UserRole } from '@/types/auth'
import { AdminUser, CreateUserPayload, UpdateUserPayload } from '@/types/user'
import { DEFAULT_PAGE_SIZE } from '@/utils/constants'
import { getApiErrorMessage } from '@/utils/error'

type ModalState = 'none' | 'create' | 'edit' | 'view' | 'password' | 'limit'

export default function UsersPage() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionLoadingId, setActionLoadingId] = useState<string | null>(null)

  const [searchTerm, setSearchTerm] = useState('')
  const [roleFilter, setRoleFilter] = useState<'all' | UserRole>('all')
  const [statusFilter, setStatusFilter] = useState<'all' | 'active' | 'inactive'>('all')
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE)
  const [currentPage, setCurrentPage] = useState(1)

  const [modalState, setModalState] = useState<ModalState>('none')
  const [selectedUser, setSelectedUser] = useState<AdminUser | null>(null)
  const [modalLoading, setModalLoading] = useState(false)

  const loadUsers = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await adminUserService.listUsers()
      setUsers(response.items)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to load users'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadUsers()
  }, [])

  const filteredUsers = useMemo(() => {
    return users.filter((user) => {
      const search = searchTerm.trim().toLowerCase()
      const matchesSearch =
        !search || user.email.toLowerCase().includes(search) || (user.full_name || '').toLowerCase().includes(search)
      const matchesRole = roleFilter === 'all' || user.role === roleFilter
      const matchesStatus =
        statusFilter === 'all' ||
        (statusFilter === 'active' && user.is_active) ||
        (statusFilter === 'inactive' && !user.is_active)
      return matchesSearch && matchesRole && matchesStatus
    })
  }, [users, searchTerm, roleFilter, statusFilter])

  const totalPages = Math.max(Math.ceil(filteredUsers.length / pageSize), 1)

  useEffect(() => {
    if (currentPage > totalPages) {
      setCurrentPage(1)
    }
  }, [currentPage, totalPages])

  const pagedUsers = useMemo(() => {
    const start = (currentPage - 1) * pageSize
    return filteredUsers.slice(start, start + pageSize)
  }, [filteredUsers, currentPage, pageSize])

  const openModal = (modal: ModalState, user: AdminUser | null = null) => {
    setSelectedUser(user)
    setModalState(modal)
  }

  const closeModal = () => {
    setSelectedUser(null)
    setModalState('none')
    setModalLoading(false)
  }

  const handleCreateUser = async (payload: CreateUserPayload | UpdateUserPayload) => {
    setModalLoading(true)
    try {
      await adminUserService.createUser(payload as CreateUserPayload)
      toast.success('User created successfully')
      closeModal()
      await loadUsers()
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to create user'))
      setModalLoading(false)
    }
  }

  const handleEditUser = async (payload: CreateUserPayload | UpdateUserPayload) => {
    if (!selectedUser) return
    setModalLoading(true)
    try {
      await adminUserService.updateUser(selectedUser.id, payload as UpdateUserPayload)
      toast.success('User updated successfully')
      closeModal()
      await loadUsers()
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to update user'))
      setModalLoading(false)
    }
  }

  const handleUpdatePassword = async (newPassword: string) => {
    if (!selectedUser) return
    setModalLoading(true)
    try {
      await adminUserService.updatePassword(selectedUser.id, { new_password: newPassword })
      toast.success('Password updated successfully')
      closeModal()
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to update password'))
      setModalLoading(false)
    }
  }

  const handleToggleStatus = async (user: AdminUser) => {
    const confirmText = user.is_active
      ? `Deactivate ${user.email}?`
      : `Activate ${user.email}?`

    if (!window.confirm(confirmText)) {
      return
    }

    setActionLoadingId(user.id)
    try {
      await adminUserService.updateStatus(user.id, !user.is_active)
      toast.success(`User ${!user.is_active ? 'activated' : 'deactivated'} successfully`)
      await loadUsers()
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to update status'))
    } finally {
      setActionLoadingId(null)
    }
  }

  const handleUpdateLimit = async (limit: number) => {
    if (!selectedUser) return
    setModalLoading(true)
    try {
      await adminUserService.updateComparisonLimit(selectedUser.id, limit)
      toast.success('Comparison limit updated successfully')
      closeModal()
      await loadUsers()
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to update comparison limit'))
      setModalLoading(false)
    }
  }

  return (
    <AppLayout>
      <div className="space-y-4">
        <div className="card p-4">
          <div className="flex flex-col lg:flex-row gap-3 lg:items-center lg:justify-between">
            <div className="flex flex-1 items-center gap-3">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search by email or name"
                  className="input pl-9"
                  value={searchTerm}
                  onChange={(e) => {
                    setSearchTerm(e.target.value)
                    setCurrentPage(1)
                  }}
                />
              </div>

              <select
                className="input max-w-[140px]"
                value={roleFilter}
                onChange={(e) => {
                  setRoleFilter(e.target.value as 'all' | UserRole)
                  setCurrentPage(1)
                }}
              >
                <option value="all">All roles</option>
                <option value="admin">Admin</option>
                <option value="user">User</option>
              </select>

              <select
                className="input max-w-[140px]"
                value={statusFilter}
                onChange={(e) => {
                  setStatusFilter(e.target.value as 'all' | 'active' | 'inactive')
                  setCurrentPage(1)
                }}
              >
                <option value="all">All status</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>

              <select
                className="input max-w-[120px]"
                value={pageSize}
                onChange={(e) => {
                  setPageSize(Number(e.target.value))
                  setCurrentPage(1)
                }}
              >
                <option value={10}>10 / page</option>
                <option value={20}>20 / page</option>
                <option value={50}>50 / page</option>
              </select>
            </div>

            <button type="button" className="btn-primary" onClick={() => openModal('create')}>
              <Plus className="w-4 h-4" />
              Create User
            </button>
          </div>
        </div>

        {loading ? (
          <div className="card p-6 animate-pulse h-72" />
        ) : error ? (
          <ErrorState title="Unable to load users" message={error} onRetry={() => void loadUsers()} />
        ) : filteredUsers.length === 0 ? (
          <EmptyState
            title="No users found"
            description="Try changing your search or filter settings, or create a new user."
          />
        ) : (
          <>
            <UsersTable
              users={pagedUsers}
              actionLoadingId={actionLoadingId}
              onView={(user) => openModal('view', user)}
              onEdit={(user) => openModal('edit', user)}
              onPassword={(user) => openModal('password', user)}
              onLimit={(user) => openModal('limit', user)}
              onToggleStatus={(user) => void handleToggleStatus(user)}
            />
            <Pagination currentPage={currentPage} totalPages={totalPages} onPageChange={setCurrentPage} />
          </>
        )}
      </div>

      {modalState === 'create' && (
        <UserFormModal mode="create" loading={modalLoading} onClose={closeModal} onSubmit={handleCreateUser} />
      )}

      {modalState === 'edit' && selectedUser && (
        <UserFormModal
          mode="edit"
          user={selectedUser}
          loading={modalLoading}
          onClose={closeModal}
          onSubmit={handleEditUser}
        />
      )}

      {modalState === 'view' && selectedUser && <UserDetailsModal user={selectedUser} onClose={closeModal} />}

      {modalState === 'password' && selectedUser && (
        <PasswordModal user={selectedUser} loading={modalLoading} onClose={closeModal} onSubmit={handleUpdatePassword} />
      )}

      {modalState === 'limit' && selectedUser && (
        <ComparisonLimitModal
          user={selectedUser}
          loading={modalLoading}
          onClose={closeModal}
          onSubmit={handleUpdateLimit}
        />
      )}
    </AppLayout>
  )
}
