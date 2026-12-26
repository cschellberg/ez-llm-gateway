import { useEffect, useId, useState } from 'react'
import { deleteLlmModel, errorText, listLlmModels, MODEL_TYPES, type ModelInfo, type ModelType } from '../api.ts'
import { Alert } from '../components.tsx'
import { clearNotice, currentNotice, navigate } from '../navigation.ts'
import { formatPrice } from '../pricing.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function LlmModelsPage() {
  return <AdminOnly title="LLM models">{(session) => <LlmModelsList session={session} />}</AdminOnly>
}

function LlmModelsList({ session }: { session: Session }) {
  const [models, setModels] = useState<ModelInfo[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(currentNotice)
  // Delete takes two clicks: the first asks for confirmation in place of the buttons.
  const [confirming, setConfirming] = useState<number | null>(null)
  const [deleting, setDeleting] = useState<number | null>(null)
  // '' (no type selected) shows every model.
  const [typeFilter, setTypeFilter] = useState<ModelType | ''>('')
  const filterId = useId()
  const shown = models?.filter((model) => !typeFilter || model.model_types.includes(typeFilter)) ?? null

  useEffect(clearNotice, [])

  useEffect(() => {
    let current = true
    listLlmModels(session.apiKey)
      .then((result) => current && setModels(result))
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the LLM models failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const remove = async (model: ModelInfo) => {
    setError(null)
    setMessage(null)
    setDeleting(model.id)
    try {
      await deleteLlmModel(session.apiKey, model.id)
      setModels((current) => current?.filter((m) => m.id !== model.id) ?? null)
      setMessage(`${model.model_name} was deleted.`)
    } catch (err) {
      setError(errorText(err, `Deleting ${model.model_name} failed.`))
    } finally {
      setDeleting(null)
      setConfirming(null)
    }
  }

  return (
    <section className="card wider">
      <div className="card-header">
        <h1>LLM models</h1>
        <button type="button" onClick={() => navigate('/admin/llm-models/add')}>
          Add model
        </button>
      </div>
      <p className="hint intro">
        The models available to the gateway (the backend fills an empty list once from an LLM). Use
        Add model to enter a new one, Edit to correct one, Duplicate
        to add a new one starting from its values, and Delete to remove one.
      </p>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      {models === null && !error && <p className="hint">Loading…</p>}
      {models !== null && models.length === 0 && (
        <p className="hint">No models yet. The backend fills this list once LLM_API_KEY is set.</p>
      )}
      {models !== null && models.length > 0 && (
        <div className="field filter">
          <label htmlFor={filterId}>Type</label>
          <select
            id={filterId}
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value as ModelType | '')
              setConfirming(null)
            }}
          >
            <option value="">All types</option>
            {MODEL_TYPES.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </div>
      )}
      {shown !== null && models !== null && models.length > 0 && shown.length === 0 && (
        <p className="hint">No {typeFilter} models.</p>
      )}
      {shown !== null && shown.length > 0 && (
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Model name</th>
                <th scope="col">Type</th>
                <th scope="col">Status</th>
                <th scope="col">Input / 1M tokens</th>
                <th scope="col">Output / 1M tokens</th>
                <th scope="col">Reasoning / 1M tokens</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {shown.map((model) => (
                <tr key={model.id}>
                  <td>{model.model_name}</td>
                  <td>{model.model_types.join(', ')}</td>
                  <td>
                    <span className={model.status === 'active' ? 'status-active' : 'badge'}>{model.status}</span>
                  </td>
                  <td className="cost">{formatPrice(model.input_cost)}</td>
                  <td className="cost">{formatPrice(model.output_cost)}</td>
                  <td className="cost">{formatPrice(model.text_reason_output_cost)}</td>
                  <td className="actions">
                    {confirming === model.id ? (
                      <span className="row-actions">
                        <span className="hint">Delete permanently?</span>
                        <button
                          type="button"
                          className="danger"
                          disabled={deleting !== null}
                          aria-label={`Confirm deleting ${model.model_name}`}
                          onClick={() => void remove(model)}
                        >
                          {deleting === model.id ? 'Deleting…' : 'Yes, delete'}
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          disabled={deleting !== null}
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
                          aria-label={`Edit ${model.model_name}`}
                          onClick={() => navigate(`/admin/llm-models/${model.id}`)}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="secondary"
                          aria-label={`Duplicate ${model.model_name}`}
                          onClick={() => navigate(`/admin/llm-models/${model.id}/duplicate`)}
                        >
                          Duplicate
                        </button>
                        <button
                          type="button"
                          className="danger"
                          disabled={deleting !== null}
                          aria-label={`Delete ${model.model_name}`}
                          onClick={() => setConfirming(model.id)}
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
        </div>
      )}
    </section>
  )
}
