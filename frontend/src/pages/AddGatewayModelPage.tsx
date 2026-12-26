import { useEffect, useId, useState, type FormEvent } from 'react'
import { addGatewayModel, errorText, listActiveLlmModels, listGatewayModels, type ModelInfo, type ModelType } from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { navigate } from '../navigation.ts'
import { formatCosts, formatPrice, groupCheapestFirst, isFree } from '../pricing.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

// model_url is written by an LLM: only link to http(s) addresses (never javascript: and the like).
function safeHttpUrl(url: string): string | null {
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : null
  } catch {
    return null
  }
}

const TYPE_LABELS: Record<ModelType, string> = { text: 'Text', image: 'Image', audio: 'Audio', video: 'Video' }

export function AddGatewayModelPage() {
  return <AdminOnly title="Add gateway model">{(session) => <AddGatewayModel session={session} />}</AdminOnly>
}

function AddGatewayModel({ session }: { session: Session }) {
  const selectId = useId()
  // Active models from llm_models that are not in the gateway yet.
  const [choices, setChoices] = useState<ModelInfo[] | null>(null)
  // Models already in the gateway, shown in the table above the form.
  const [inGateway, setInGateway] = useState<ModelInfo[] | null>(null)
  const [selectedName, setSelectedName] = useState('')
  const [modelApiKey, setModelApiKey] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  const selected = choices?.find((model) => model.model_name === selectedName) ?? null

  useEffect(() => {
    let current = true
    Promise.all([listActiveLlmModels(session.apiKey), listGatewayModels(session.apiKey)])
      .then(([active, gatewayModels]) => {
        if (!current) return
        const taken = new Set(gatewayModels.map((model) => model.model_name))
        setChoices(active.filter((model) => !taken.has(model.model_name)))
        setInGateway(gatewayModels)
      })
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the models failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const onSelect = (name: string) => {
    setSelectedName(name)
    setMessage(null)
    setError(null)
  }

  const onSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selected) return
    setError(null)
    setMessage(null)
    if (!modelApiKey.trim()) {
      setError('Enter the API key for this model.')
      return
    }
    setSaving(true)
    try {
      const added = await addGatewayModel(session.apiKey, selected.model_name, modelApiKey.trim())
      setMessage('Model successfully saved to gateway.')
      setInGateway((current) =>
        [...(current ?? []), added].sort((a, b) => a.model_name.localeCompare(b.model_name)),
      )
      setChoices((current) => current?.filter((model) => model.model_name !== selected.model_name) ?? null)
      setSelectedName('')
      setModelApiKey('')
    } catch (err) {
      setError(errorText(err, 'Saving the model to the gateway failed.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="card wide">
      <h1>Add gateway model</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}

      <h2 className="section-title">Models in your gateway</h2>
      {inGateway === null && !error && <p className="hint">Loading…</p>}
      {inGateway !== null && inGateway.length === 0 && (
        <p className="hint section-gap">No models in the gateway yet.</p>
      )}
      {inGateway !== null && inGateway.length > 0 && (
        <div className="table-scroll section-gap">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Model name</th>
                <th scope="col">Type</th>
                <th scope="col">Input / 1M tokens</th>
                <th scope="col">Output / 1M tokens</th>
                <th scope="col">Reasoning / 1M tokens</th>
              </tr>
            </thead>
            <tbody>
              {inGateway.map((model) => (
                <tr key={model.id}>
                  <td>
                    {model.model_name}
                    {model.status === 'inactive' && <span className="badge">inactive</span>}
                  </td>
                  <td>{model.model_types.join(', ')}</td>
                  <td className="cost">{formatPrice(model.input_cost)}</td>
                  <td className="cost">{formatPrice(model.output_cost)}</td>
                  <td className="cost">{formatPrice(model.text_reason_output_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <h2 className="section-title">Add a model</h2>

      <form onSubmit={onSave}>
        <div className="field">
          <label htmlFor={selectId}>Model</label>
          <select
            id={selectId}
            value={selectedName}
            disabled={choices === null || choices.length === 0}
            onChange={(e) => onSelect(e.target.value)}
          >
            <option value="">
              {choices === null
                ? 'Loading…'
                : choices.length === 0
                  ? 'No active models left to add'
                  : 'Choose a model…'}
            </option>
            {choices &&
              groupCheapestFirst(choices).map((group) => (
                <optgroup key={group.type} label={`${TYPE_LABELS[group.type]} – cheapest first`}>
                  {group.models.map((model) => (
                    <option key={model.id} value={model.model_name}>
                      {model.model_name}
                      {isFree(model) ? ' (free)' : ''} – {formatCosts(model)}
                    </option>
                  ))}
                </optgroup>
              ))}
          </select>
          {choices !== null && choices.length === 0 && (
            <p className="hint">
              Every active model is already in the gateway, or the model list hasn’t been built yet.
            </p>
          )}
        </div>

        {selected && (
          <div className="model-details" aria-live="polite">
            <h2>{selected.model_name}</h2>
            <dl className="details">
              <dt>Description</dt>
              <dd>{selected.model_description}</dd>
              <dt>Types</dt>
              <dd>{selected.model_types.join(', ')}</dd>
              <dt>Cost</dt>
              <dd>{formatCosts(selected)}</dd>
              <dt>URL</dt>
              <dd>
                {safeHttpUrl(selected.model_url) ? (
                  <a href={safeHttpUrl(selected.model_url) ?? undefined} target="_blank" rel="noopener noreferrer">
                    {selected.model_url}
                  </a>
                ) : (
                  selected.model_url || 'not available'
                )}
              </dd>
            </dl>
          </div>
        )}

        {selected && (
          <Field
            label="API key"
            type="password"
            autoComplete="off"
            spellCheck={false}
            hint={`The provider API key used to call ${selected.model_name}.`}
            value={modelApiKey}
            onChange={(e) => setModelApiKey(e.target.value)}
          />
        )}

        <div className="button-row">
          <button type="button" className="secondary" onClick={() => navigate('/admin/models')}>
            Cancel
          </button>
          {selected && (
            <button type="submit" disabled={saving}>
              {saving ? 'Saving…' : 'Save'}
            </button>
          )}
        </div>
      </form>

    </section>
  )
}
