import { useState, type FormEvent } from 'react'
import { MIN_PASSWORD_LENGTH, register } from '../api.ts'
import { Alert, ApiKeyBox, Field } from '../components.tsx'
import { Link } from '../Link.tsx'
import { saveSession } from '../session.ts'

export function RegisterPage() {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [registered, setRegistered] = useState<{ email: string; apiKey: string } | null>(null)

  const onSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)
    if (password.length < MIN_PASSWORD_LENGTH) {
      setError(`Password must be at least ${MIN_PASSWORD_LENGTH} characters.`)
      return
    }
    if (password !== confirm) {
      setError('Passwords do not match.')
      return
    }
    setSubmitting(true)
    try {
      const result = await register(email.trim(), password)
      saveSession({ email: result.email, role: result.role, apiKey: result.api_key, passwordChangeRequired: false })
      setRegistered({ email: result.email, apiKey: result.api_key })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Registration failed.')
    } finally {
      setSubmitting(false)
    }
  }

  if (registered) {
    return (
      <section className="card">
        <h1>Account created</h1>
        <Alert kind="success">You are registered and signed in as {registered.email}.</Alert>
        <ApiKeyBox apiKey={registered.apiKey} />
      </section>
    )
  }

  return (
    <section className="card">
      <h1>Register</h1>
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
          autoComplete="new-password"
          required
          minLength={MIN_PASSWORD_LENGTH}
          hint={`At least ${MIN_PASSWORD_LENGTH} characters.`}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <Field
          label="Confirm password"
          type="password"
          autoComplete="new-password"
          required
          value={confirm}
          onChange={(e) => setConfirm(e.target.value)}
        />
        <button type="submit" disabled={submitting}>
          {submitting ? 'Creating account…' : 'Register'}
        </button>
      </form>
      <p className="footer-links">
        Already registered? <Link to="/login">Log in</Link>
      </p>
    </section>
  )
}
