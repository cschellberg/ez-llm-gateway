import { useEffect, useId, useState, type FormEvent } from 'react'
import { addLlmModel, errorText, getLlmModel, updateLlmModel, type LlmModelUpdate, type ModelInfo } from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { navigate } from '../navigation.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function EditLlmModelPage({ id }: { id: number }) {
  return (
    <AdminOnly title="Edit LLM model">
      {(session) => <LlmModelForm key={id} session={session} id={id} />}
    </AdminOnly>
  )
}

export function AddLlmModelPage() {
  return <AdminOnly title="Add LLM model">{(session) => <LlmModelForm session={session} id={null} />}</AdminOnly>
}

const MODEL_TYPES = ['text', 'image', 'audio', 'video'] as const
const STATUSES = ['active', 'inactive'] as const

// The prices are edited as text; empty means unknown.
type FormState = Omit<LlmModelUpdate, 'input_cost' | 'output_cost'> & { input_cost: string; output_cost: string }

function toForm(model: ModelInfo): FormState {
  const { id: _id, input_cost, output_cost, ...fields } = model
  return {
    ...fields,
    input_cost: input_cost === null ? '' : String(input_cost),
    output_cost: output_cost === null ? '' : String(output_cost),
  }
}

/** The price as a number, null if empty, or undefined if it isn't a number of 0 or more. */
function parseCost(text: string): number | null | undefined {
  if (!text.trim()) return null
  const cost = Number(text)
  return Number.isFinite(cost) && cost >= 0 ? cost : undefined
}

const EMPTY_MODEL: FormState = {
  model_name: '',
  model_description: '',
  model_url: '',
  input_cost: '',
  output_cost: '',
  model_type: 'text',
  status: 'active',
}

/** Edits the model with this id, or adds a new model when id is null. */
function LlmModelForm({ session, id }: { session: Session; id: number | null }) {
  const fieldId = useId()
  const title = id === null ? 'Add LLM model' : 'Edit LLM model'
  const [form, setForm] = useState<FormState | null>(id === null ? EMPTY_MODEL : null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (id === null) return
    let current = true
    getLlmModel(session.apiKey, id)
      .then((model) => current && setForm(toForm(model)))
      .catch((err: unknown) => current && setLoadError(errorText(err, 'Loading the LLM model failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey, id])

  const set = <K extends keyof FormState>(field: K, value: FormState[K]) => {
    setForm((current) => (current ? { ...current, [field]: value } : current))
    setMessage(null)
  }

  const backToList = () => navigate('/admin/llm-models')

  const onSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!form) return
    setError(null)
    setMessage(null)
    if (!form.model_name.trim()) {
      setError('Model name can’t be empty.')
      return
    }
    const input_cost = parseCost(form.input_cost)
    const output_cost = parseCost(form.output_cost)
    if (input_cost === undefined || output_cost === undefined) {
      setError(`${input_cost === undefined ? 'Input' : 'Output'} cost must be a number of 0 or more, or empty.`)
      return
    }
    const model: LlmModelUpdate = { ...form, input_cost, output_cost }
    setSaving(true)
    try {
      if (id === null) {
        const added = await addLlmModel(session.apiKey, model)
        // Ready for the next model.
        setForm(EMPTY_MODEL)
        setMessage(`${added.model_name} was added.`)
      } else {
        setForm(toForm(await updateLlmModel(session.apiKey, id, model)))
        setMessage('LLM model saved.')
      }
    } catch (err) {
      setError(errorText(err, 'Saving the LLM model failed.'))
    } finally {
      setSaving(false)
    }
  }

  if (loadError) {
    return (
      <section className="card wide">
        <h1>{title}</h1>
        <Alert kind="error">{loadError}</Alert>
        <div className="button-row">
          <button type="button" className="secondary" onClick={backToList}>
            Back to list
          </button>
        </div>
      </section>
    )
  }

  if (!form) {
    return (
      <section className="card wide">
        <h1>{title}</h1>
        <p className="hint">Loading…</p>
      </section>
    )
  }

  return (
    <section className="card wide">
      <h1>{title}</h1>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      <form onSubmit={onSave}>
        {id !== null && <Field label="ID" value={String(id)} readOnly disabled />}
        <Field
          label="Model name"
          required
          maxLength={255}
          value={form.model_name}
          onChange={(e) => set('model_name', e.target.value)}
        />
        <div className="field">
          <label htmlFor={`${fieldId}-description`}>Description</label>
          <textarea
            id={`${fieldId}-description`}
            rows={4}
            value={form.model_description}
            onChange={(e) => set('model_description', e.target.value)}
          />
        </div>
        <Field
          label="URL"
          type="url"
          maxLength={2048}
          value={form.model_url}
          onChange={(e) => set('model_url', e.target.value)}
        />
        <div className="field-row">
          <Field
            label="Input cost (USD per 1M tokens)"
            type="number"
            min={0}
            step="any"
            inputMode="decimal"
            value={form.input_cost}
            onChange={(e) => set('input_cost', e.target.value)}
          />
          <Field
            label="Output cost (USD per 1M tokens)"
            type="number"
            min={0}
            step="any"
            inputMode="decimal"
            value={form.output_cost}
            onChange={(e) => set('output_cost', e.target.value)}
          />
        </div>
        <p className="hint">Leave a cost empty if it’s unknown or the model isn’t priced per token.</p>
        <div className="field-row">
          <div className="field">
            <label htmlFor={`${fieldId}-type`}>Type</label>
            <select
              id={`${fieldId}-type`}
              value={form.model_type}
              onChange={(e) => set('model_type', e.target.value as LlmModelUpdate['model_type'])}
            >
              {MODEL_TYPES.map((type) => (
                <option key={type} value={type}>
                  {type}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor={`${fieldId}-status`}>Status</label>
            <select
              id={`${fieldId}-status`}
              value={form.status}
              onChange={(e) => set('status', e.target.value as LlmModelUpdate['status'])}
            >
              {STATUSES.map((status) => (
                <option key={status} value={status}>
                  {status}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="button-row">
          <button type="button" className="secondary" onClick={backToList}>
            {id === null ? 'Back to list' : 'Cancel'}
          </button>
          <button type="submit" disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </section>
  )
}
