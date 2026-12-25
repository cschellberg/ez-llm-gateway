import { useState, type FormEvent } from 'react'
import { login } from '../api.ts'
import { Alert, ApiKeyBox, Field } from '../components.tsx'
import { Link } from '../Link.tsx'
import { navigate } from '../navigation.ts'
import { saveSession, useSession } from '../session.ts'

export function LoginPage() {
  const session = useSession()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [justSignedIn, setJustSignedIn] = useState(false)

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const result = await login(email.trim(), password)
      saveSession({
        email: result.email,
        role: result.role,
        apiKey: result.api_key,
        passwordChangeRequired: result.password_change_required,
      })
      setPassword('')
      if (result.password_change_required) {
        navigate('/change-password')
      } else {
        setJustSignedIn(true)
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed.')
    } finally {
      setSubmitting(false)
    }
  }

  if (justSignedIn && session) {
    return (
      <section className="card">
        <h1>Signed in</h1>
        <Alert kind="success">
          Welcome, {session.email}
          {session.role === 'admin' ? ' (admin)' : ''}.
        </Alert>
        <ApiKeyBox apiKey={session.apiKey} />
        <p className="footer-links">
          <Link to="/chat-window">Chat</Link> ·{' '}
          {session.role === 'admin' && (
            <>
              <Link to="/admin/models">Gateway models</Link> ·{' '}
            </>
          )}
          <Link to="/change-password">Change password</Link>
        </p>
      </section>
    )
  }

  return (
    <section className="card">
      <h1>Log in</h1>
      {session && !justSignedIn && (
        <Alert kind="info">
          You are signed in as {session.email}. Logging in again replaces that session.
        </Alert>
      )}
      {error && <Alert kind="error">{error}</Alert>}
      <form onSubmit={onSubmit}>
        <Field
          label="Email"
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <button type="submit" disabled={submitting}>
          {submitting ? 'Logging in…' : 'Log in'}
        </button>
      </form>
      <p className="footer-links">
        No account yet? <Link to="/register">Register</Link>
      </p>
    </section>
  )
}
