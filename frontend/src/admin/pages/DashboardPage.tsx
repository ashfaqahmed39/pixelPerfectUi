import { useEffect, useMemo, useState } from 'react'
import { Activity, Gauge, Shield, Users } from 'lucide-react'
import AppLayout from '@/admin/components/layout/AppLayout'
import StatCard from '@/admin/components/common/StatCard'
import ErrorState from '@/admin/components/common/ErrorState'
import { adminUserService } from '@/admin/services/adminUserService'
import { AdminUser } from '@/admin/types/user'
import { getApiErrorMessage } from '@/admin/utils/error'

export default function DashboardPage() {
  const [users, setUsers] = useState<AdminUser[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const loadData = async () => {
    setLoading(true)
    setError('')
    try {
      const response = await adminUserService.listUsers()
      setUsers(response.items)
    } catch (err) {
      setError(getApiErrorMessage(err, 'Failed to load dashboard data'))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    void loadData()
  }, [])

  const stats = useMemo(() => {
    const totalUsers = users.length
    const activeUsers = users.filter((user) => user.is_active).length
    const adminUsers = users.filter((user) => user.role === 'admin').length
    const totalLimit = users.reduce((sum, user) => sum + user.comparison_limit, 0)
    const totalUsed = users.reduce((sum, user) => sum + user.comparison_used, 0)
    const totalRemaining = users.reduce((sum, user) => sum + user.remaining_comparisons, 0)

    return { totalUsers, activeUsers, adminUsers, totalLimit, totalUsed, totalRemaining }
  }, [users])

  return (
    <AppLayout>
      {loading ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <div key={index} className="card p-4 animate-pulse h-28" />
          ))}
        </div>
      ) : error ? (
        <ErrorState title="Unable to load dashboard" message={error} onRetry={() => void loadData()} />
      ) : (
        <div className="space-y-5">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <StatCard label="Total users" value={stats.totalUsers} icon={<Users className="w-5 h-5" />} />
            <StatCard label="Active users" value={stats.activeUsers} icon={<Activity className="w-5 h-5" />} />
            <StatCard label="Admin users" value={stats.adminUsers} icon={<Shield className="w-5 h-5" />} />
            <StatCard
              label="Quota utilization"
              value={`${stats.totalLimit > 0 ? Math.round((stats.totalUsed / stats.totalLimit) * 100) : 0}%`}
              icon={<Gauge className="w-5 h-5" />}
              hint={`${stats.totalUsed} used / ${stats.totalLimit} total`}
            />
          </div>

          <div className="card p-5">
            <h2 className="text-lg font-semibold text-slate-900 mb-4">Comparison Quota Overview</h2>
            <div className="grid md:grid-cols-3 gap-4">
              <div className="rounded-xl bg-blue-50 border border-blue-100 p-4">
                <p className="text-sm text-blue-700">Total comparison limit</p>
                <p className="text-2xl font-bold text-blue-900 mt-1">{stats.totalLimit}</p>
              </div>
              <div className="rounded-xl bg-amber-50 border border-amber-100 p-4">
                <p className="text-sm text-amber-700">Total used comparisons</p>
                <p className="text-2xl font-bold text-amber-900 mt-1">{stats.totalUsed}</p>
              </div>
              <div className="rounded-xl bg-emerald-50 border border-emerald-100 p-4">
                <p className="text-sm text-emerald-700">Total remaining comparisons</p>
                <p className="text-2xl font-bold text-emerald-900 mt-1">{stats.totalRemaining}</p>
              </div>
            </div>
          </div>
        </div>
      )}
    </AppLayout>
  )
}
