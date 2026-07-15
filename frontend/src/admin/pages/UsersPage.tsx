import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, Plus, Search } from 'lucide-react'
import { toast } from 'react-toastify'
import AppLayout from '@/admin/components/layout/AppLayout'
import EmptyState from '@/admin/components/common/EmptyState'
import ErrorState from '@/admin/components/common/ErrorState'
import Pagination from '@/admin/components/common/Pagination'
import ComparisonLimitModal from '@/admin/components/users/ComparisonLimitModal'
import PasswordModal from '@/admin/components/users/PasswordModal'
import UserDetailsModal from '@/admin/components/users/UserDetailsModal'
import UserFormModal from '@/admin/components/users/UserFormModal'
import UsersTable from '@/admin/components/users/UsersTable'
import { adminUserService } from '@/admin/services/adminUserService'
import { UserRole } from '@/admin/types/auth'
import { AdminUser, CreateUserPayload, UpdateUserPayload } from '@/admin/types/user'
import { DEFAULT_PAGE_SIZE } from '@/admin/utils/constants'
import { getApiErrorMessage } from '@/admin/utils/error'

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
          <div className="flex flex-col xl:flex-row gap-3 xl:items-center xl:justify-between">
            <div className="grid flex-1 grid-cols-1 gap-3 md:grid-cols-[minmax(260px,1fr)_140px_140px_120px]">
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

              <div className="relative">
                <select
                  className="select-field"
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
                <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500" />
              </div>

              <div className="relative">
                <select
                  className="select-field"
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
                <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500" />
              </div>

              <div className="relative">
                <select
                  className="select-field"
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
                <ChevronDown className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-500" />
              </div>
            </div>

            <button type="button" className="btn-primary h-[46px] shrink-0 px-5" onClick={() => openModal('create')}>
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
