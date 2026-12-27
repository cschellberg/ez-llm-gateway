import { useEffect, useState } from 'react'
import { deleteLlmProvider, errorText, listLlmProviders, type LlmProvider } from '../api.ts'
import { Alert } from '../components.tsx'
import { clearNotice, currentNotice, navigate } from '../navigation.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function ProvidersPage() {
  return <AdminOnly title="Providers">{(session) => <ProvidersList session={session} />}</AdminOnly>
}

function ProvidersList({ session }: { session: Session }) {
  const [providers, setProviders] = useState<LlmProvider[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(currentNotice)
  // Delete takes two clicks: the first asks for confirmation in place of the buttons.
  const [confirming, setConfirming] = useState<number | null>(null)
  const [deleting, setDeleting] = useState(false)

  useEffect(clearNotice, [])

  useEffect(() => {
    let current = true
    listLlmProviders(session.apiKey)
      .then((result) => current && setProviders(result))
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the providers failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const remove = async (provider: LlmProvider) => {
    setError(null)
    setMessage(null)
    setDeleting(true)
    try {
      await deleteLlmProvider(session.apiKey, provider.id)
      setProviders((current) => current?.filter((p) => p.id !== provider.id) ?? null)
      setMessage(`${provider.provider_name} was deleted.`)
    } catch (err) {
      setError(errorText(err, `Deleting ${provider.provider_name} failed.`))
    } finally {
      setDeleting(false)
      setConfirming(null)
    }
  }

  return (
    <section className="card wide">
      <div className="card-header">
        <h1>Providers</h1>
        <button type="button" onClick={() => navigate('/admin/providers/add')}>
          Add provider
        </button>
      </div>
      <p className="hint intro">
        The companies whose models are in the LLM models list. A provider can be deleted once no model uses it.
      </p>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      {providers === null && !error && <p className="hint">Loading…</p>}
      {providers !== null && providers.length === 0 && (
        <p className="hint">No providers yet. Use “Add provider” to add one.</p>
      )}
      {providers !== null && providers.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Provider name</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {providers.map((provider) => (
              <tr key={provider.id}>
                <td>{provider.provider_name}</td>
                <td className="actions">
                  {confirming === provider.id ? (
                    <span className="row-actions">
                      <span className="hint">Delete permanently?</span>
                      <button
                        type="button"
                        className="danger"
                        disabled={deleting}
                        aria-label={`Confirm deleting ${provider.provider_name}`}
                        onClick={() => void remove(provider)}
                      >
                        {deleting ? 'Deleting…' : 'Yes, delete'}
                      </button>
                      <button
                        type="button"
                        className="secondary"
                        disabled={deleting}
                        onClick={() => setConfirming(null)}
                      >
                        Cancel
                      </button>
                    </span>
                  ) : (
                    <span className="row-actions">
                      <button
                        type="button"
                        className="secondary"
                        aria-label={`Edit ${provider.provider_name}`}
                        onClick={() => navigate(`/admin/providers/${provider.id}`)}
                      >
                        Edit
                      </button>
                      <button
                        type="button"
                        className="danger"
                        disabled={deleting}
                        aria-label={`Delete ${provider.provider_name}`}
                        onClick={() => setConfirming(provider.id)}
                      >
                        Delete
                      </button>
                    </span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
