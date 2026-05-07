import { Inbox } from 'lucide-react'

export default function EmptyState({ title, description }: { title: string; description: string }) {
  return (
    <div className="card p-10 text-center">
      <Inbox className="w-10 h-10 mx-auto text-slate-400 mb-3" />
      <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
      <p className="text-slate-600 mt-1">{description}</p>
    </div>
  )
}
