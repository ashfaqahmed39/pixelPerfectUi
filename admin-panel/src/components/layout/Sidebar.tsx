import { BarChart3, Layers, Settings, Users } from 'lucide-react'
import { NavLink } from 'react-router-dom'

const navItems = [
  { to: '/dashboard', label: 'Dashboard', icon: BarChart3 },
  { to: '/users', label: 'Users', icon: Users },
  { to: '/settings', label: 'System Config', icon: Settings },
]

export default function Sidebar() {
  return (
    <aside className="w-64 bg-slate-900 text-slate-200 h-screen sticky top-0 p-4 hidden md:block overflow-y-auto">
      <div className="flex items-center gap-3 px-3 py-4 border-b border-slate-800 mb-6">
        <div className="p-2 rounded-lg bg-primary-600">
          <Layers className="w-5 h-5 text-white" />
        </div>
        <div>
          <p className="font-semibold">Pixel Perfect UI</p>
          <p className="text-xs text-slate-400">Admin Panel</p>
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
                `flex items-center gap-3 px-3 py-2.5 rounded-lg transition-colors ${
                  isActive ? 'bg-primary-600 text-white' : 'text-slate-300 hover:bg-slate-800'
                }`
              }
            >
              <Icon className="w-4 h-4" />
              {item.label}
            </NavLink>
          )
        })}
      </nav>
    </aside>
  )
}
