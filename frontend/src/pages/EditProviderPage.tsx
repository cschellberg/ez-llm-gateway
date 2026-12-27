import { useEffect, useState, type FormEvent } from 'react'
import { addLlmProvider, errorText, getLlmProvider, updateLlmProvider } from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { navigate } from '../navigation.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function AddProviderPage() {
  return <AdminOnly title="Add provider">{(session) => <ProviderForm session={session} id={null} />}</AdminOnly>
}

export function EditProviderPage({ id }: { id: number }) {
  return (
    <AdminOnly title="Edit provider">{(session) => <ProviderForm key={id} session={session} id={id} />}</AdminOnly>
  )
}

const backToList = () => navigate('/admin/providers')

/** Edits the provider with this id, or adds a new one when id is null. */
function ProviderForm({ session, id }: { session: Session; id: number | null }) {
  const title = id === null ? 'Add provider' : 'Edit provider'
  const [loaded, setLoaded] = useState(id === null)
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  // The backend never returns the stored key, only whether there is one.
  const [hasKey, setHasKey] = useState(false)
  const [newKey, setNewKey] = useState('')
  const [removeKey, setRemoveKey] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (id === null) return
    let current = true
    getLlmProvider(session.apiKey, id)
      .then((provider) => {
        if (!current) return
        setName(provider.provider_name)
        setUrl(provider.external_url)
        setHasKey(provider.has_api_key)
        setLoaded(true)
      })
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the provider failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey, id])

  const onSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError(null)
    if (!name.trim()) {
      setError('Provider name can’t be empty.')
      return
    }
    const provider = { provider_name: name, external_url: url }
    setSaving(true)
    try {
      const saved =
        id === null
          ? await addLlmProvider(session.apiKey, { ...provider, api_key: newKey })
          : await updateLlmProvider(session.apiKey, id, {
              ...provider,
              api_key: removeKey ? '' : newKey.trim() || null,
            })
      navigate('/admin/providers', `${saved.provider_name} was ${id === null ? 'added' : 'saved'}.`)
    } catch (err) {
      setError(errorText(err, 'Saving the provider failed.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="card wide">
      <h1>{title}</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {!loaded ? (
        error ? (
          <div className="button-row">
            <button type="button" className="secondary" onClick={backToList}>
              Back to list
            </button>
          </div>
        ) : (
          <p className="hint">Loading…</p>
        )
      ) : (
        <form onSubmit={(event) => void onSave(event)}>
          <Field
            label="Provider name"
            required
            maxLength={255}
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
          <Field
            label="External URL"
            type="url"
            maxLength={2048}
            required
            placeholder="https://api.openai.com/v1"
            hint="Base URL of the provider’s OpenAI-compatible API. The queries to its models are sent there."
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <Field
            label="API key"
            type="password"
            autoComplete="off"
            spellCheck={false}
            hint={
              (hasKey ? 'A key is stored. Leave this empty to keep it, or enter a new one to replace it. ' : '') +
              'All of this provider’s models are called with it.'
            }
            value={newKey}
            disabled={removeKey}
            onChange={(e) => setNewKey(e.target.value)}
          />
          {hasKey && (
            <div className="field checkbox-group">
              <label>
                <input type="checkbox" checked={removeKey} onChange={(e) => setRemoveKey(e.target.checked)} />
                Remove the stored API key
              </label>
            </div>
          )}
          <div className="button-row">
            <button type="button" className="secondary" onClick={backToList}>
              Cancel
            </button>
            <button type="submit" disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
