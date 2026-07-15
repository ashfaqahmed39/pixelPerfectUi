import { AlertTriangle } from 'lucide-react'

export default function ErrorState({
  title,
  message,
  onRetry,
}: {
  title: string
  message: string
  onRetry?: () => void
}) {
  return (
    <div className="card p-10 text-center">
      <AlertTriangle className="w-10 h-10 mx-auto text-amber-500 mb-3" />
      <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
      <p className="text-slate-600 mt-1">{message}</p>
      {onRetry && (
        <button type="button" className="btn-primary mt-4" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  )
}
