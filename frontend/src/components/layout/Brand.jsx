import { BookOpen } from 'lucide-react'
import { Link } from 'react-router-dom'

export default function Brand({ to = '/dashboard', onClick }) {
  return (
    <Link to={to} onClick={onClick} className="inline-flex items-center gap-2.5 rounded-lg text-lg font-bold tracking-tight text-ink">
      <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent text-white"><BookOpen size={19} aria-hidden="true" /></span>
      AskCampus
    </Link>
  )
}
