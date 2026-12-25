// Shared bits for the admin-only screens.
import type { ReactNode } from 'react'
import { Alert } from '../components.tsx'
import { Link } from '../Link.tsx'
import { useSession, type Session } from '../session.ts'

/** Renders `children(session)` only for a signed-in admin with no pending password change. */
export function AdminOnly({ title, children }: { title: string; children: (session: Session) => ReactNode }) {
  const session = useSession()
  let problem: ReactNode = null
  if (!session) {
    problem = (
      <>
        This screen is for the admin. <Link to="/login">Log in</Link>
      </>
    )
  } else if (session.role !== 'admin') {
    problem = 'This screen is only available to the admin.'
  } else if (session.passwordChangeRequired) {
    problem = (
      <>
        Change your temporary password first. <Link to="/change-password">Change password</Link>
      </>
    )
  }
  if (problem) {
    return (
      <section className="card">
        <h1>{title}</h1>
        <Alert kind="info">{problem}</Alert>
      </section>
    )
  }
  return <>{children(session as Session)}</>
}
