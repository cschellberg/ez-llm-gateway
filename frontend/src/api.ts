// Calls to the backend API (proxied to port 8080 by Vite).
import type { Role } from './session.ts'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

interface ValidationIssue {
  loc?: (string | number)[]
  msg?: string
}

const FIELD_LABELS: Record<string, string> = {
  email: 'Email',
  password: 'Password',
  old_password: 'Current password',
  new_password: 'New password',
  model_description: 'Description',
  model_url: 'URL',
  input_cost: 'Input cost',
  output_cost: 'Output cost',
  text_reason_output_cost: 'Text reasoning output cost',
  model_types: 'Types',
  status: 'Status',
  model_name: 'Model',
  query: 'Query',
  session_id: 'Session',
  model_api_key: 'API key',
}

// Validation issues shown at most; an imported file can have hundreds.
const MAX_ISSUES = 5

// FastAPI returns `detail` as a string, or as a list of validation issues.
function errorMessage(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const issues = detail as ValidationIssue[]
    const shown = issues
      .slice(0, MAX_ISSUES)
      .map((issue) => {
        // In a list of models (the import) the location is ['body', <index>, <field>, ...].
        const index = issue.loc?.[1]
        const inList = typeof index === 'number'
        const field = String((inList ? issue.loc?.[2] : issue.loc?.[issue.loc.length - 1]) ?? '')
        const fieldLabel = FIELD_LABELS[field] ?? field
        const label = inList ? [`Entry ${index + 1}`, fieldLabel].filter(Boolean).join(', ') : fieldLabel
        const msg = (issue.msg ?? 'is invalid').replace(/^Value error, /, '')
        return label ? `${label}: ${msg}` : msg
      })
      .join('. ')
    return issues.length > MAX_ISSUES ? `${shown}. And ${issues.length - MAX_ISSUES} more.` : shown
  }
  if (status >= 500) return 'The server had a problem. Please try again.'
  return `Request failed (${status}).`
}

/** The message of an error thrown by these functions, or `fallback`. */
export function errorText(err: unknown, fallback: string): string {
  return err instanceof Error && err.message ? err.message : fallback
}

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE'

async function send<T>(method: Method, path: string, body?: unknown, apiKey?: string): Promise<T> {
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`

  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Is the backend running on port 8080?')
  }

  if (response.status === 204) return undefined as T
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    // The Vite proxy answers 502/504 when the backend is down.
    if ((response.status === 502 || response.status === 504) && data === null) {
      throw new ApiError(0, 'Cannot reach the server. Is the backend running on port 8080?')
    }
    throw new ApiError(response.status, errorMessage(response.status, data))
  }
  return data as T
}

function request<T>(path: string, body: unknown, apiKey?: string): Promise<T> {
  return send<T>('POST', path, body, apiKey)
}

export interface LoginResponse {
  email: string
  role: Role
  api_key: string
  password_change_required: boolean
}

export interface RegisterResponse {
  email: string
  role: Role
  api_key: string
}

export const MIN_PASSWORD_LENGTH = 8

export function login(email: string, password: string) {
  return request<LoginResponse>('/auth/login', { email, password })
}

export function register(email: string, password: string) {
  return request<RegisterResponse>('/auth/register', { email, password })
}

export function changePassword(apiKey: string, oldPassword: string, newPassword: string) {
  return request<void>('/auth/change-password', { old_password: oldPassword, new_password: newPassword }, apiKey)
}

// --- Models (admin screens) ---------------------------------------------------

export const MODEL_TYPES = ['text', 'image', 'audio', 'video'] as const
export type ModelType = (typeof MODEL_TYPES)[number]
export type ModelStatus = 'active' | 'inactive'

/** A model from llm_models; the gateway list uses the same shape (its id is the gateway entry's id). */
export interface ModelInfo {
  id: number
  model_name: string
  model_description: string
  model_url: string
  /** USD per 1 million input tokens; null if unknown. */
  input_cost: number | null
  /** USD per 1 million output tokens; null if unknown. */
  output_cost: number | null
  /** USD per 1 million text reasoning output tokens (not covered by output_cost). */
  text_reason_output_cost: number
  /** Every output type the model can produce; at least one. */
  model_types: ModelType[]
  status: ModelStatus
}

export function listGatewayModels(apiKey: string) {
  return send<ModelInfo[]>('GET', '/gateway-models', undefined, apiKey)
}

export function listActiveLlmModels(apiKey: string) {
  return send<ModelInfo[]>('GET', '/llm-models/active', undefined, apiKey)
}

export function addGatewayModel(apiKey: string, modelName: string, modelApiKey: string) {
  return send<ModelInfo>('POST', '/gateway-models', { model_name: modelName, model_api_key: modelApiKey }, apiKey)
}

export function removeGatewayModel(apiKey: string, modelName: string) {
  // Model names can contain '/', which the backend route accepts; encode everything else.
  const path = modelName.split('/').map(encodeURIComponent).join('/')
  return send<void>('DELETE', `/gateway-models/${path}`, undefined, apiKey)
}

// --- LLM models editor (admin) -------------------------------------------------

export type LlmModelUpdate = Omit<ModelInfo, 'id'>

export function listLlmModels(apiKey: string) {
  return send<ModelInfo[]>('GET', '/llm-models', undefined, apiKey)
}

export function getLlmModel(apiKey: string, id: number) {
  return send<ModelInfo>('GET', `/llm-models/${id}`, undefined, apiKey)
}

/** Add a model to llm_models (409 if the name is already used). */
export function addLlmModel(apiKey: string, model: LlmModelUpdate) {
  return send<ModelInfo>('POST', '/llm-models', model, apiKey)
}

export function updateLlmModel(apiKey: string, id: number, model: LlmModelUpdate) {
  return send<ModelInfo>('PUT', `/llm-models/${id}`, model, apiKey)
}

/** Delete an LLM model (409 if it is still in the gateway). */
export function deleteLlmModel(apiKey: string, id: number) {
  return send<void>('DELETE', `/llm-models/${id}`, undefined, apiKey)
}

/** Write all LLM models to a new timestamped JSON file in the backend's model_exports folder. */
export function exportLlmModels(apiKey: string) {
  return send<{ file_name: string; exported: number }>('POST', '/llm-models/export', undefined, apiKey)
}

/**
 * Add or update LLM models from the contents of an export file, matched by model name. The backend
 * validates the entries; if any is invalid, nothing is imported.
 */
export function importLlmModels(apiKey: string, fileText: string) {
  let models: unknown
  try {
    models = JSON.parse(fileText)
  } catch {
    throw new Error("The file isn't valid JSON.")
  }
  if (!Array.isArray(models)) throw new Error('The file must contain a list of models, like an exported file.')
  return send<{ added: number; updated: number }>('POST', '/llm-models/import', models, apiKey)
}

// --- Chat ----------------------------------------------------------------------

export interface ChatResponse {
  session_id: string
  model_name: string
  /** The output type of this answer. */
  model_type: ModelType
  response: string
  /** For image, audio and video answers: where to get the file (see getChatMedia). */
  media_url: string | null
  media_mime_type: string | null
  /** Every model queried with the last question, in order; the last one answered. */
  queried_models: string[]
}

/** Send a query to the gateway's state graph. Leave out sessionId to start a new session. */
export function sendChat(apiKey: string, query: string, sessionId: string | null) {
  return send<ChatResponse>('POST', '/chat', { query, session_id: sessionId ?? undefined }, apiKey)
}

/**
 * Ask the session's last query again with a model that hasn't been queried with it yet (the
 * cheapest one of the same type). The model that answers becomes the session's model.
 */
export function requeryChat(apiKey: string, sessionId: string) {
  return send<ChatResponse>('POST', '/chat', { session_id: sessionId, requery: true }, apiKey)
}

/** The file of an image, audio or video answer. It needs the API key, so it can't be used as a plain src. */
export async function getChatMedia(apiKey: string, mediaUrl: string): Promise<Blob> {
  const response = await fetch(mediaUrl, { headers: { Authorization: `Bearer ${apiKey}` } })
  if (!response.ok) throw new ApiError(response.status, `Loading the file failed (${response.status}).`)
  return response.blob()
}

// --- Dashboard (admin) ------------------------------------------------------------

export interface GatewayModelMetrics {
  model_name: string
  successful_invocations: number
  failed_invocations: number
  error_count: number
  /** USD spent since `since` (tokens x cost per 1M tokens); null if a price is unknown. */
  daily_cost: number | null
}

/** Metrics of every gateway model; daily_cost covers the time from `since` (e.g. local midnight) on. */
export function listGatewayMetrics(apiKey: string, since: Date) {
  const query = new URLSearchParams({ since: since.toISOString() })
  return send<GatewayModelMetrics[]>('GET', `/gateway-models/metrics?${query}`, undefined, apiKey)
}

export interface GatewayError {
  id: number
  error_message: string
  created_at: string
}

/** All recorded errors of one gateway model, newest first. */
export function listGatewayErrors(apiKey: string, modelName: string) {
  const query = new URLSearchParams({ model_name: modelName })
  return send<GatewayError[]>('GET', `/gateway-models/errors?${query}`, undefined, apiKey)
}
