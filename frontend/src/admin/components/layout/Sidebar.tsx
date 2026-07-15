import { BarChart3, Layers, LogOut, Settings, Users } from 'lucide-react'
import { NavLink, useNavigate } from 'react-router-dom'
import { useAuth } from '@/admin/hooks/useAuth'

const navItems = [
  { to: '/admin/dashboard', label: 'Dashboard', icon: BarChart3 },
  { to: '/admin/users', label: 'Users', icon: Users },
  { to: '/admin/settings', label: 'System Config', icon: Settings },
]

export default function Sidebar() {
  const { logout } = useAuth()
  const navigate = useNavigate()

  return (
    <aside className="w-64 bg-white/90 backdrop-blur text-gray-700 h-screen sticky top-0 p-4 hidden md:flex md:flex-col border-r border-gray-200 shadow-sm">
      <div>
        <div className="flex items-center gap-3 px-3 py-4 border-b border-gray-200 mb-6">
          <div className="p-2 rounded-xl bg-primary-600 shadow-sm">
            <Layers className="w-5 h-5 text-white" />
          </div>
          <div>
            <p className="font-semibold text-gray-900">Pixel Perfect UI</p>
            <p className="text-xs text-gray-500">Admin Panel</p>
          </div>
        </div>

        <nav className="space-y-2">
          {navItems.map((item) => {
            const Icon = item.icon
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3 py-2.5 rounded-xl font-medium transition-colors ${
                    isActive ? 'bg-primary-600 text-white shadow-sm' : 'text-gray-600 hover:bg-primary-50 hover:text-primary-700'
                  }`
                }
              >
                <Icon className="w-4 h-4" />
                {item.label}
              </NavLink>
            )
          })}
        </nav>
      </div>

      <div className="mt-auto border-t border-gray-200 pt-4">
        <button
          type="button"
          onClick={() => {
            logout()
            navigate('/admin/login')
          }}
          className="flex w-full items-center gap-3 px-3 py-2.5 rounded-xl font-medium text-gray-600 hover:bg-primary-50 hover:text-primary-700 transition-colors"
        >
          <LogOut className="w-4 h-4" />
          Logout
        </button>
      </div>
    </aside>
  )
}
