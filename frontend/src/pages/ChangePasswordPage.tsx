import { useState, type FormEvent } from 'react'
import { ApiError, MIN_PASSWORD_LENGTH, changePassword } from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { Link } from '../Link.tsx'
import { clearSession, updateSession, useSession } from '../session.ts'

export function ChangePasswordPage() {
  const session = useSession()
  const [oldPassword, setOldPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [done, setDone] = useState(false)

  if (!session) {
    return (
      <section className="card">
        <h1>Change password</h1>
        <Alert kind="info">
          You need to be signed in to change your password. <Link to="/login">Log in</Link>
        </Alert>
      </section>
    )
  }

  if (done) {
    return (
      <section className="card">
        <h1>Password changed</h1>
        <Alert kind="success">Your new password is saved. Use it the next time you log in.</Alert>
      </section>
    )
  }

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)
    if (newPassword.length < MIN_PASSWORD_LENGTH) {
      setError(`New password must be at least ${MIN_PASSWORD_LENGTH} characters.`)
      return
    }
    if (newPassword !== confirm) {
      setError('New passwords do not match.')
      return
    }
    if (newPassword === oldPassword) {
      setError('New password must be different from the current one.')
      return
    }
    setSubmitting(true)
    try {
      await changePassword(session.apiKey, oldPassword, newPassword)
      updateSession({ passwordChangeRequired: false })
      setDone(true)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearSession()
        setError('Your session is no longer valid. Please log in again.')
      } else {
        setError(err instanceof Error ? err.message : 'Changing the password failed.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <section className="card">
      <h1>Change password</h1>
      {session.passwordChangeRequired && (
        <Alert kind="info">
          You signed in with a temporary password. Choose a new password to continue.
        </Alert>
      )}
      {error && <Alert kind="error">{error}</Alert>}
      <form onSubmit={onSubmit}>
        <input type="email" name="username" autoComplete="username" value={session.email} readOnly hidden />
        <Field
          label={session.passwordChangeRequired ? 'Temporary password' : 'Current password'}
          type="password"
          autoComplete="current-password"
          required
          value={oldPassword}
          onChange={(e) => setOldPassword(e.target.value)}
        />
        <Field
          label="New password"
          type="password"
          autoComplete="new-password"
          required
          minLength={MIN_PASSWORD_LENGTH}
          hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
        />
        <Field
          label="Confirm new password"
          type="password"
          autoComplete="new-password"
          required
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <button type="submit" disabled={submitting}>
          {submitting ? 'Saving…' : 'Change password'}
        </button>
      </form>
    </section>
  )
}
