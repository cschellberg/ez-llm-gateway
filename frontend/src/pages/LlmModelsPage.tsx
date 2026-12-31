import { useEffect, useId, useRef, useState } from 'react'
import {
  deleteLlmModel,
  errorText,
  exportLlmModels,
  importLlmModels,
  listLlmModels,
  MODEL_TYPES,
  setLlmModelStatus,
  type ModelInfo,
  type ModelStatus,
  type ModelType,
} from '../api.ts'
import { Alert } from '../components.tsx'
import { clearNotice, currentNotice, navigate } from '../navigation.ts'
import { formatPrice } from '../pricing.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'
import { TestModelDialog } from './TestModelDialog.tsx'

const STATUS_MESSAGES: Record<ModelStatus, string> = {
  active: 'is active again.',
  paused: 'is now paused. Use Resume to activate it again.',
  inactive: 'is now inactive. To activate it again, use Edit.',
}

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
  // The status change being saved.
  const [changing, setChanging] = useState<{ id: number; status: ModelStatus } | null>(null)
  // The model whose test popup is open.
  const [testing, setTesting] = useState<ModelInfo | null>(null)
  const [exporting, setExporting] = useState(false)
  const [importing, setImporting] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  // '' (no type selected) shows every model.
  const [typeFilter, setTypeFilter] = useState<ModelType | ''>('')
  const [activeOnly, setActiveOnly] = useState(false)
  const filterId = useId()
  const shown =
    models?.filter(
      (model) =>
        (!typeFilter || model.model_types.includes(typeFilter)) && (!activeOnly || model.status === 'active'),
    ) ?? null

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

  const changeStatus = async (model: ModelInfo, status: ModelStatus) => {
    setError(null)
    setMessage(null)
    setChanging({ id: model.id, status })
    try {
      const updated = await setLlmModelStatus(session.apiKey, model.id, status)
      setModels((current) => current?.map((m) => (m.id === updated.id ? updated : m)) ?? null)
      setMessage(`${updated.model_name} ${STATUS_MESSAGES[status]}`)
    } catch (err) {
      setError(errorText(err, `Changing the status of ${model.model_name} failed.`))
    } finally {
      setChanging(null)
    }
  }

  const exportModels = async () => {
    setError(null)
    setMessage(null)
    setExporting(true)
    try {
      const { file_name, exported } = await exportLlmModels(session.apiKey)
      setMessage(`Exported ${exported} ${exported === 1 ? 'model' : 'models'} to model_exports/${file_name}.`)
    } catch (err) {
      setError(errorText(err, 'Exporting the LLM models failed.'))
    } finally {
      setExporting(false)
    }
  }

  const importModels = async (file: File) => {
    setError(null)
    setMessage(null)
    setConfirming(null)
    setImporting(true)
    try {
      const { added, updated } = await importLlmModels(session.apiKey, await file.text())
      setMessage(`Imported ${file.name}: ${added} added, ${updated} updated.`)
      setModels(await listLlmModels(session.apiKey))
    } catch (err) {
      setError(errorText(err, `Importing ${file.name} failed.`))
    } finally {
      setImporting(false)
    }
  }

  const statusButton = (model: ModelInfo, status: ModelStatus, label: string, busyLabel: string) => (
    <button
      type="button"
      className="secondary"
      disabled={changing !== null || importing}
      aria-label={`${label} ${model.model_name}`}
      onClick={() => void changeStatus(model, status)}
    >
      {changing?.id === model.id && changing.status === status ? busyLabel : label}
    </button>
  )

  return (
    <section className="card widest">
      <div className="card-header">
        <h1>LLM models</h1>
        <span className="row-actions">
          <input
            ref={fileInput}
            type="file"
            accept=".json,application/json"
            hidden
            onChange={(e) => {
              const file = e.target.files?.[0]
              e.target.value = '' // so that picking the same file again also counts as a change
              if (file) void importModels(file)
            }}
          />
          <button
            type="button"
            className="secondary"
            disabled={importing || deleting !== null}
            onClick={() => fileInput.current?.click()}
          >
            {importing ? 'Importing…' : 'Import'}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={exporting || !models?.length}
            onClick={() => void exportModels()}
          >
            {exporting ? 'Exporting…' : 'Export'}
          </button>
          <button type="button" onClick={() => navigate('/admin/llm-models/add')}>
            Add model
          </button>
        </span>
      </div>
      <p className="hint intro">
        The models available to the gateway (the backend fills an empty list from llm_models.json). Use
        Add model to enter a new one, Edit to correct one, Duplicate
        to add a new one starting from its values, Test to try one, Pause to stop the
        gateway from choosing one until you click Resume, Inactivate to retire one, and Delete to remove one. Export saves all models,
        whatever the filters show, to a JSON file on the server. Import reads such a file from your computer: new
        models are added, and models with the same name are updated.
      </p>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      {models === null && !error && <p className="hint">Loading…</p>}
      {models !== null && models.length === 0 && (
        <p className="hint">No models yet. The backend imports them from init_files/llm_models.json when it starts.</p>
      )}
      {models !== null && models.length > 0 && (
        <div className="filters">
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
          <div className="toggle" role="group" aria-label="Status">
            {[false, true].map((value) => (
              <button
                key={String(value)}
                type="button"
                className={`toggle-option${activeOnly === value ? '' : ' secondary'}`}
                aria-pressed={activeOnly === value}
                onClick={() => {
                  setActiveOnly(value)
                  setConfirming(null)
                }}
              >
                {value ? 'Active only' : 'All models'}
              </button>
            ))}
          </div>
        </div>
      )}
      {shown !== null && models !== null && models.length > 0 && shown.length === 0 && (
        <p className="hint">No {[activeOnly && 'active', typeFilter].filter(Boolean).join(' ')} models.</p>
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
                  <td className="nowrap">{model.model_name}</td>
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
                        {model.status === 'active' && statusButton(model, 'paused', 'Pause', 'Pausing…')}
                        {model.status === 'paused' && statusButton(model, 'active', 'Resume', 'Resuming…')}
                        {model.status !== 'inactive' &&
                          statusButton(model, 'inactive', 'Inactivate', 'Inactivating…')}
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
                          className="secondary"
                          aria-label={`Test ${model.model_name}`}
                          onClick={() => setTesting(model)}
                        >
                          Test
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
      {testing && <TestModelDialog apiKey={session.apiKey} model={testing} onClose={() => setTesting(null)} />}
    </section>
  )
}
