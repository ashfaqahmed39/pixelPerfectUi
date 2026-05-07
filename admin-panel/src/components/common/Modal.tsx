import { X } from 'lucide-react'
import { ReactNode } from 'react'

export default function Modal({
  title,
  onClose,
  children,
  widthClass = 'max-w-xl',
}: {
  title: string
  onClose: () => void
  children: ReactNode
  widthClass?: string
}) {
  return (
    <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm flex items-center justify-center p-4">
      <div className={`w-full ${widthClass} bg-white rounded-2xl border border-slate-200 shadow-soft`}>
        <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
          <button type="button" onClick={onClose} className="p-2 rounded-lg hover:bg-slate-100 text-slate-500">
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  )
}
