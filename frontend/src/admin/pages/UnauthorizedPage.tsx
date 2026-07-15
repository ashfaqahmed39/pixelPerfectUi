import { Link } from 'react-router-dom'
import { ShieldX } from 'lucide-react'

export default function UnauthorizedPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4">
      <div className="card max-w-md w-full p-8 text-center">
        <ShieldX className="w-10 h-10 text-rose-500 mx-auto mb-3" />
        <h1 className="text-2xl font-bold text-slate-900">Access Denied</h1>
        <p className="text-slate-600 mt-2">You are authenticated, but your account is not authorized for admin routes.</p>
        <Link to="/admin/login" className="btn-primary mt-5">
          Go to Login
        </Link>
      </div>
    </div>
  )
}
