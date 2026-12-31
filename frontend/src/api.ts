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
  provider_id: 'Provider',
  provider_name: 'Provider name',
  external_url: 'External URL',
  input_cost: 'Input cost',
  output_cost: 'Output cost',
  text_reason_output_cost: 'Text reasoning output cost',
  hourly_cost_limit: 'Hourly cost limit',
  model_types: 'Output types',
  input_types: 'Input types',
  status: 'Status',
  model_name: 'Model',
  query: 'Query',
  files: 'Files',
  session_id: 'Session',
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
  return receive<T>(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
}

async function receive<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, init)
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
/** What a model can read; every model reads text. */
export const INPUT_TYPES = ['text', 'image', 'audio'] as const
export type InputType = (typeof INPUT_TYPES)[number]
/** Only active models are used by the gateway; paused means temporarily off, inactive retired. */
export const MODEL_STATUSES = ['active', 'inactive', 'paused'] as const
export type ModelStatus = (typeof MODEL_STATUSES)[number]

/** A model from llm_models; the gateway list uses the same shape (its id is the gateway entry's id). */
export interface ModelInfo {
  id: number
  model_name: string
  model_description: string
  provider_id: number
  provider_name: string
  /** Base URL of the provider's API; empty if unknown. */
  external_url: string
  /** USD per 1 million input tokens; null if unknown. */
  input_cost: number | null
  /** USD per 1 million output tokens; null if unknown. */
  output_cost: number | null
  /** USD per 1 million text reasoning output tokens (not covered by output_cost). */
  text_reason_output_cost: number
  /** USD per hour; the admin gets an email when the model costs more. */
  hourly_cost_limit: number
  /** Every output type the model can produce; at least one. */
  model_types: ModelType[]
  input_types: InputType[]
  status: ModelStatus
}

export function listGatewayModels(apiKey: string) {
  return send<ModelInfo[]>('GET', '/gateway-models', undefined, apiKey)
}

export function listActiveLlmModels(apiKey: string) {
  return send<ModelInfo[]>('GET', '/llm-models/active', undefined, apiKey)
}

/** Add a model to the gateway (400 if no API key is stored for its provider). */
export function addGatewayModel(apiKey: string, modelName: string) {
  return send<ModelInfo>('POST', '/gateway-models', { model_name: modelName }, apiKey)
}

export function removeGatewayModel(apiKey: string, modelName: string) {
  // Model names can contain '/', which the backend route accepts; encode everything else.
  const path = modelName.split('/').map(encodeURIComponent).join('/')
  return send<void>('DELETE', `/gateway-models/${path}`, undefined, apiKey)
}

// --- LLM models editor (admin) -------------------------------------------------

export type LlmModelUpdate = Omit<ModelInfo, 'id' | 'provider_name' | 'external_url' | 'hourly_cost_limit'> & {
  /** Left out: the backend's DEFAULT_HOURLY_COST_LIMIT. */
  hourly_cost_limit?: number
}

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

/** Change an LLM model's status; its other fields stay as they are stored now. */
export async function setLlmModelStatus(apiKey: string, id: number, status: ModelStatus) {
  // The PUT replaces every field, so start from the stored model and not from a list loaded earlier.
  const model = await getLlmModel(apiKey, id)
  return updateLlmModel(apiKey, id, { ...model, status })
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

/** Send a fixed, simple query to the model with the API key stored for its provider. */
export function testLlmModel(apiKey: string, id: number) {
  return send<{ successful: boolean; error: string | null }>('POST', `/llm-models/${id}/test`, undefined, apiKey)
}

// --- Providers (admin) -----------------------------------------------------------

/** A provider from llm_providers. Its API key is never returned. */
export interface LlmProvider {
  id: number
  provider_name: string
  /** Base URL of the provider's OpenAI-compatible API, where its models are called. */
  external_url: string
  has_api_key: boolean
}

export interface LlmProviderUpdate {
  provider_name: string
  external_url: string
  /** null keeps the stored key; an empty string removes it. */
  api_key: string | null
}

export function listLlmProviders(apiKey: string) {
  return send<LlmProvider[]>('GET', '/llm-providers', undefined, apiKey)
}

export function getLlmProvider(apiKey: string, id: number) {
  return send<LlmProvider>('GET', `/llm-providers/${id}`, undefined, apiKey)
}

/** Add a provider (409 if the name is already used). */
export function addLlmProvider(apiKey: string, provider: LlmProviderUpdate & { api_key: string }) {
  return send<LlmProvider>('POST', '/llm-providers', provider, apiKey)
}

export function updateLlmProvider(apiKey: string, id: number, provider: LlmProviderUpdate) {
  return send<LlmProvider>('PUT', `/llm-providers/${id}`, provider, apiKey)
}

/** Delete a provider (409 if it still has models). */
export function deleteLlmProvider(apiKey: string, id: number) {
  return send<void>('DELETE', `/llm-providers/${id}`, undefined, apiKey)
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

/** A file uploaded to send with a query. */
export interface ChatFile {
  file_name: string
  name: string
  mime_type: string
}

// The backend's limits (graph/attachments.py).
export const MAX_CHAT_FILES = 5
const MAX_CHAT_FILE_MB = 10

/** Upload a text, image or audio file; the backend works out its type and rejects any other. */
export async function uploadChatFile(apiKey: string, file: File): Promise<ChatFile> {
  if (file.size > MAX_CHAT_FILE_MB * 1024 * 1024) {
    throw new Error(`Files can be at most ${MAX_CHAT_FILE_MB} MB.`)
  }
  const query = new URLSearchParams({ name: file.name })
  return receive<ChatFile>(`/chat/files?${query}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/octet-stream', Authorization: `Bearer ${apiKey}` },
    body: file,
  })
}

/** Where to get an uploaded file (see getChatMedia). */
export const chatFileUrl = (file: ChatFile) => `/chat/media/${file.file_name}`

/**
 * Send a query to the gateway's state graph, with any uploaded files. Leave out sessionId to start a
 * new session. modelName is the gateway model to answer with; with null the gateway chooses.
 */
export function sendChat(
  apiKey: string,
  query: string,
  files: ChatFile[],
  sessionId: string | null,
  modelName: string | null,
) {
  return send<ChatResponse>(
    'POST',
    '/chat',
    { query, files, session_id: sessionId ?? undefined, model_name: modelName ?? undefined },
    apiKey,
  )
}

/**
 * Ask the session's last query again with modelName or, if it's null, with a model that hasn't been
 * queried with it yet (the cheapest one of the same type). The model that answers becomes the session's model.
 */
export function requeryChat(apiKey: string, sessionId: string, modelName: string | null) {
  return send<ChatResponse>(
    'POST',
    '/chat',
    { session_id: sessionId, requery: true, model_name: modelName ?? undefined },
    apiKey,
  )
}

/** The file of an image, audio or video answer, or an uploaded one. It needs the API key, so it can't be used as a plain src. */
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
  /** USD spent in the period (tokens x cost per 1M tokens); null if a price is unknown. */
  cost: number | null
}

/** From start (inclusive) to end (exclusive). */
export interface Period {
  start: Date
  end: Date
}

const periodQuery = ({ start, end }: Period) => ({ start: start.toISOString(), end: end.toISOString() })

/** Invocations and cost of every gateway model in the period. */
export function listGatewayMetrics(apiKey: string, period: Period) {
  const query = new URLSearchParams(periodQuery(period))
  return send<GatewayModelMetrics[]>('GET', `/gateway-models/metrics?${query}`, undefined, apiKey)
}

/** The time in ISO 8601 with the local offset, e.g. 2026-01-31T00:00:00-05:00 (the report shows times in it). */
function localIso(date: Date): string {
  const offset = -date.getTimezoneOffset()
  const pad = (n: number) => String(n).padStart(2, '0')
  const local = new Date(date.getTime() + offset * 60_000).toISOString().slice(0, 19)
  const minutes = Math.abs(offset)
  return `${local}${offset < 0 ? '-' : '+'}${pad(Math.floor(minutes / 60))}:${pad(minutes % 60)}`
}

/** Emails the metrics of the period to the signed-in admin; returns the address. */
export function sendGatewayReport(apiKey: string, period: Period) {
  const query = new URLSearchParams({ start: localIso(period.start), end: localIso(period.end) })
  return send<{ email: string }>('POST', `/gateway-models/report?${query}`, undefined, apiKey)
}

/** One error message of a model, with how often it occurred in the period. */
export interface GatewayError {
  /** null for failures without a message. */
  error: string | null
  count: number
  last_at: string
}

/** One gateway model's errors in the period, each different message once, newest first. */
export function listGatewayErrors(apiKey: string, modelName: string, period: Period) {
  const query = new URLSearchParams({ model_name: modelName, ...periodQuery(period) })
  return send<GatewayError[]>('GET', `/gateway-models/errors?${query}`, undefined, apiKey)
}
