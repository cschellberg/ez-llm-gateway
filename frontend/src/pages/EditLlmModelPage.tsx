import { useEffect, useId, useState, type FormEvent } from 'react'
import {
  addLlmModel,
  errorText,
  getLlmModel,
  INPUT_TYPES,
  listLlmProviders,
  MODEL_STATUSES,
  MODEL_TYPES,
  updateLlmModel,
  type InputType,
  type LlmModelUpdate,
  type LlmProvider,
  type ModelInfo,
  type ModelType,
} from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { Link } from '../Link.tsx'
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

/** The add form, filled with the values of the model with this id. */
export function DuplicateLlmModelPage({ id }: { id: number }) {
  return (
    <AdminOnly title="Duplicate LLM model">
      {(session) => <LlmModelForm key={id} session={session} id={null} copyFrom={id} />}
    </AdminOnly>
  )
}

type CostField = 'input_cost' | 'output_cost' | 'text_reason_output_cost' | 'hourly_cost_limit'

// The prices are edited as text; empty means unknown (0 for the reasoning cost, the backend's
// default for the hourly limit).
type FormState = Omit<LlmModelUpdate, CostField> & Record<CostField, string>

function toForm(model: ModelInfo): FormState {
  const {
    id: _id,
    provider_name: _providerName,
    external_url: _externalUrl,
    input_cost,
    output_cost,
    text_reason_output_cost,
    hourly_cost_limit,
    ...fields
  } = model
  return {
    ...fields,
    input_cost: input_cost === null ? '' : String(input_cost),
    output_cost: output_cost === null ? '' : String(output_cost),
    text_reason_output_cost: String(text_reason_output_cost),
    hourly_cost_limit: String(hourly_cost_limit),
  }
}

/** The price as a number, null if empty, or undefined if it isn't a number of 0 or more. */
function parseCost(text: string): number | null | undefined {
  if (!text.trim()) return null
  const cost = Number(text)
  return Number.isFinite(cost) && cost >= 0 ? cost : undefined
}

// No provider has this id: nothing is selected yet.
const NO_PROVIDER = 0

const EMPTY_MODEL: FormState = {
  model_name: '',
  model_description: '',
  provider_id: NO_PROVIDER,
  input_cost: '0',
  output_cost: '0',
  text_reason_output_cost: '0',
  hourly_cost_limit: '',
  model_types: ['text'],
  input_types: ['text'],
  status: 'active',
}

interface LlmModelFormProps {
  session: Session
  id: number | null
  copyFrom?: number
}

/** Edits the model with this id, or adds a new model (starting from the model copyFrom, if given) when id is null. */
function LlmModelForm({ session, id, copyFrom }: LlmModelFormProps) {
  const sourceId = id ?? copyFrom ?? null
  const fieldId = useId()
  const title = id !== null ? 'Edit LLM model' : copyFrom === undefined ? 'Add LLM model' : 'Duplicate LLM model'
  const [form, setForm] = useState<FormState | null>(sourceId === null ? EMPTY_MODEL : null)
  const [providers, setProviders] = useState<LlmProvider[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (sourceId === null) return
    let current = true
    getLlmModel(session.apiKey, sourceId)
      .then((model) => current && setForm(toForm(model)))
      .catch((err: unknown) => current && setLoadError(errorText(err, 'Loading the LLM model failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey, sourceId])

  useEffect(() => {
    let current = true
    listLlmProviders(session.apiKey)
      .then((result) => current && setProviders(result))
      .catch((err: unknown) => current && setLoadError(errorText(err, 'Loading the providers failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const set = <K extends keyof FormState>(field: K, value: FormState[K]) => {
    setForm((current) => (current ? { ...current, [field]: value } : current))
  }

  const toggleType = (type: ModelType, checked: boolean) => {
    if (!form) return
    set('model_types', MODEL_TYPES.filter((t) => (t === type ? checked : form.model_types.includes(t))))
  }

  const toggleInputType = (type: InputType, checked: boolean) => {
    if (!form) return
    set('input_types', INPUT_TYPES.filter((t) => (t === type ? checked : form.input_types.includes(t))))
  }

  const backToList = () => navigate('/admin/llm-models')

  const onSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!form) return
    setError(null)
    if (!form.model_name.trim()) {
      setError('Model name can’t be empty.')
      return
    }
    if (form.provider_id === NO_PROVIDER) {
      setError('Choose a provider.')
      return
    }
    if (form.model_types.length === 0) {
      setError('Choose at least one output type.')
      return
    }
    const input_cost = parseCost(form.input_cost)
    const output_cost = parseCost(form.output_cost)
    if (input_cost === undefined || output_cost === undefined) {
      setError(`${input_cost === undefined ? 'Input' : 'Output'} cost must be a number of 0 or more, or empty.`)
      return
    }
    const reason_cost = parseCost(form.text_reason_output_cost)
    if (reason_cost === undefined) {
      setError('Text reasoning output cost must be a number of 0 or more.')
      return
    }
    const hourly_limit = parseCost(form.hourly_cost_limit)
    if (hourly_limit === undefined) {
      setError('Hourly cost limit must be a number of 0 or more, or empty.')
      return
    }
    const model: LlmModelUpdate = {
      ...form,
      input_cost,
      output_cost,
      text_reason_output_cost: reason_cost ?? 0,
      hourly_cost_limit: hourly_limit ?? undefined,
    }
    setSaving(true)
    try {
      if (id === null) {
        const added = await addLlmModel(session.apiKey, model)
        navigate('/admin/llm-models', `${added.model_name} was added.`)
      } else {
        const saved = await updateLlmModel(session.apiKey, id, model)
        navigate('/admin/llm-models', `${saved.model_name} was saved.`)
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

  if (!form || !providers) {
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
      <form onSubmit={onSave}>
        {id !== null && <Field label="ID" value={String(id)} readOnly disabled />}
        <Field
          label="Model name"
          hint={copyFrom === undefined ? undefined : 'Change the name: each model needs its own.'}
          autoFocus={copyFrom !== undefined}
          required
          maxLength={255}
          value={form.model_name}
          onChange={(e) => set('model_name', e.target.value)}
        />
        <div className="field">
          <label htmlFor={`${fieldId}-provider`}>Provider</label>
          <select
            id={`${fieldId}-provider`}
            value={form.provider_id}
            onChange={(e) => set('provider_id', Number(e.target.value))}
          >
            {form.provider_id === NO_PROVIDER && <option value={NO_PROVIDER}>Choose a provider…</option>}
            {providers.map((provider) => (
              <option key={provider.id} value={provider.id}>
                {provider.provider_name}
              </option>
            ))}
          </select>
          <p className="hint">
            Not in the list? Add it under <Link to="/admin/providers">Providers</Link> first.
          </p>
        </div>
        <div className="field">
          <label htmlFor={`${fieldId}-description`}>Description</label>
          <textarea
            id={`${fieldId}-description`}
            rows={4}
            value={form.model_description}
            onChange={(e) => set('model_description', e.target.value)}
          />
        </div>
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
        <p className="hint">Leave these empty if the cost is unknown or the model isn’t priced per token.</p>
        <Field
          label="Text reasoning output cost (USD per 1M tokens)"
          hint="Reasoning tokens are charged at this cost instead of the output cost. Many providers charge the same for both."
          type="number"
          min={0}
          step="any"
          inputMode="decimal"
          value={form.text_reason_output_cost}
          onChange={(e) => set('text_reason_output_cost', e.target.value)}
        />
        <Field
          label="Hourly cost limit (USD)"
          hint="The admin gets an email when the model costs more than this in an hour. Leave it empty for the gateway’s default."
          type="number"
          min={0}
          step="any"
          inputMode="decimal"
          value={form.hourly_cost_limit}
          onChange={(e) => set('hourly_cost_limit', e.target.value)}
        />
        <fieldset className="field checkbox-group">
          <legend>Input types</legend>
          {INPUT_TYPES.map((type) => (
            <label key={type}>
              <input
                type="checkbox"
                checked={form.input_types.includes(type)}
                disabled={type === 'text'}
                onChange={(e) => toggleInputType(type, e.target.checked)}
              />
              {type}
            </label>
          ))}
        </fieldset>
        <p className="hint">
          What the model can read. For a query with attached images or audio, the gateway only chooses models that
          read them. Every model reads text.
        </p>
        <div className="field-row">
          <fieldset className="field checkbox-group">
            <legend>Output types (one or more)</legend>
            {MODEL_TYPES.map((type) => (
              <label key={type}>
                <input
                  type="checkbox"
                  checked={form.model_types.includes(type)}
                  onChange={(e) => toggleType(type, e.target.checked)}
                />
                {type}
              </label>
            ))}
          </fieldset>
          <div className="field">
            <label htmlFor={`${fieldId}-status`}>Status</label>
            <select
              id={`${fieldId}-status`}
              value={form.status}
              onChange={(e) => set('status', e.target.value as LlmModelUpdate['status'])}
            >
              {MODEL_STATUSES.map((status) => (
                <option key={status} value={status}>
                  {status}
                </option>
              ))}
            </select>
          </div>
        </div>
        <div className="button-row">
          <button type="button" className="secondary" onClick={backToList}>
            Cancel
          </button>
          <button type="submit" disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </section>
  )
}
