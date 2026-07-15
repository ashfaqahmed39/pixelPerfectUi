import { Link } from 'react-router-dom'

export default function NotFoundPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4">
      <div className="card max-w-md w-full p-8 text-center">
        <p className="text-primary-600 text-sm font-semibold">404</p>
        <h1 className="text-2xl font-bold text-slate-900 mt-1">Page not found</h1>
        <p className="text-slate-600 mt-2">The page you are looking for does not exist.</p>
        <Link to="/admin/dashboard" className="btn-primary mt-5">
          Back to Dashboard
        </Link>
      </div>
    </div>
  )
}
