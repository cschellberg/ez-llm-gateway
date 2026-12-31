import { useEffect, useId, useRef, useState, type ChangeEvent, type FormEvent, type KeyboardEvent } from 'react'
import {
  ApiError,
  chatFileUrl,
  errorText,
  getChatMedia,
  listGatewayModels,
  MAX_CHAT_FILES,
  requeryChat,
  sendChat,
  uploadChatFile,
  type ChatFile,
  type ChatResponse,
  type ModelInfo,
} from '../api.ts'
import { Alert } from '../components.tsx'
import { Link } from '../Link.tsx'
import { useSession, type Session } from '../session.ts'

// What the file dialog offers; the backend checks the contents.
const FILE_TYPES = 'image/png,image/jpeg,image/webp,audio/mpeg,audio/wav,text/*,.txt,.md,.csv,.json,.mp3,.wav'

interface Turn {
  query: string
  /** The files sent with the query. */
  files: ChatFile[]
  response?: string
  /** The file of an image, audio or video answer. */
  mediaUrl?: string
  mediaMimeType?: string
  modelName?: string
  /** Models queried with this question before the one that answered. */
  triedModels?: string[]
  /** True while a request for this turn is in flight. */
  pending?: boolean
  /** The model couldn't answer; the backend kept the query, so another model can be tried. */
  failed?: boolean
}

/** The backend answers 502 when the chosen model couldn't answer; it then keeps the query. */
const queryKept = (err: unknown) => err instanceof ApiError && err.status === 502

const answered = (turn: Turn, result: ChatResponse): Turn => ({
  query: turn.query,
  files: turn.files,
  response: result.response,
  mediaUrl: result.media_url ?? undefined,
  mediaMimeType: result.media_mime_type ?? undefined,
  modelName: result.model_name,
  triedModels: result.queried_models.filter((name) => name !== result.model_name),
})

/** Shows an image, audio clip or video (generated or attached), with a link to save it. */
function MediaFile({ apiKey, url, mimeType, label }: { apiKey: string; url: string; mimeType: string; label: string }) {
  const [src, setSrc] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    let objectUrl: string | null = null
    getChatMedia(apiKey, url)
      .then((blob) => {
        if (!current) return
        objectUrl = URL.createObjectURL(blob)
        setSrc(objectUrl)
        setError(null)
      })
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the file failed.')))
    return () => {
      current = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [apiKey, url])

  if (error) return <Alert kind="error">{error}</Alert>
  if (!src) return <p className="hint">Loading…</p>
  return (
    <div className="chat-media">
      {mimeType.startsWith('image/') ? (
        <img src={src} alt={label} />
      ) : mimeType.startsWith('audio/') ? (
        <audio src={src} controls aria-label={label} />
      ) : (
        <video src={src} controls aria-label={label} />
      )}
      <a href={src} download={url.split('/').pop()}>
        Download
      </a>
    </div>
  )
}

export function ChatPage() {
  const session = useSession()
  if (!session || session.passwordChangeRequired) {
    return (
      <section className="card">
        <h1>Chat</h1>
        <Alert kind="info">
          {session ? (
            <>
              Change your temporary password first. <Link to="/change-password">Change password</Link>
            </>
          ) : (
            <>
              You need to be signed in to chat. <Link to="/login">Log in</Link>
            </>
          )}
        </Alert>
      </section>
    )
  }
  return <ChatWindow session={session} />
}

function ChatWindow({ session }: { session: Session }) {
  const queryId = useId()
  const modelId = useId()
  // The backend keeps the conversation (state graph checkpoints) for this session id.
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [query, setQuery] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  // The active gateway models, for the dropdown.
  const [models, setModels] = useState<ModelInfo[]>([])
  const [modelsError, setModelsError] = useState<string | null>(null)
  // The gateway model the user picked; '' (the default) lets the gateway choose.
  const [picked, setPicked] = useState('')
  // The last answer came from a picked model, so the gateway will choose afresh once nothing is picked.
  const [lastPicked, setLastPicked] = useState(false)
  // Files to send with the next query; they are uploaded as soon as they are chosen.
  const [files, setFiles] = useState<ChatFile[]>([])
  const [uploading, setUploading] = useState(false)
  const responseEnd = useRef<HTMLDivElement>(null)
  const queryBox = useRef<HTMLTextAreaElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    responseEnd.current?.scrollIntoView({ block: 'nearest' })
  }, [turns])

  useEffect(() => {
    let current = true
    listGatewayModels(session.apiKey)
      .then((result) => current && setModels(result.filter((m) => m.status === 'active')))
      .catch((err: unknown) => current && setModelsError(errorText(err, 'Loading the models failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const updateLastTurn = (update: (turn: Turn) => Turn) =>
    setTurns((current) => current.map((turn, index) => (index === current.length - 1 ? update(turn) : turn)))

  const onFilesChosen = async (event: ChangeEvent<HTMLInputElement>) => {
    const chosen = [...(event.target.files ?? [])]
    event.target.value = '' // so that the same file can be chosen again
    if (!chosen.length) return
    setError(null)
    if (files.length + chosen.length > MAX_CHAT_FILES) {
      setError(`You can attach up to ${MAX_CHAT_FILES} files to a query.`)
      return
    }
    setUploading(true)
    const problems: string[] = []
    for (const file of chosen) {
      try {
        const uploaded = await uploadChatFile(session.apiKey, file)
        setFiles((current) => [...current, uploaded])
      } catch (err) {
        problems.push(`${file.name}: ${errorText(err, 'Uploading the file failed.')}`)
      }
    }
    if (problems.length) setError(problems.join(' '))
    setUploading(false)
    queryBox.current?.focus()
  }

  const submit = async () => {
    const text = query.trim()
    if (!text || sending || uploading) return
    // Chosen here rather than by the backend, so a failed first query can still be requeried.
    const id = sessionId ?? crypto.randomUUID().replaceAll('-', '')
    setSessionId(id)
    setError(null)
    setSending(true)
    setTurns((current) => [...current, { query: text, files, pending: true }])
    setQuery('')
    setFiles([])
    try {
      const result = await sendChat(session.apiKey, text, files, id, picked || null)
      // If the picked model failed, the gateway answered with one it chose itself.
      setLastPicked(picked === result.model_name)
      updateLastTurn((turn) => answered(turn, result))
    } catch (err) {
      setError(errorText(err, 'The query failed.'))
      if (queryKept(err)) {
        // The backend kept the query: show it as unanswered so it can go to another model.
        updateLastTurn((turn) => ({
          query: turn.query,
          files: turn.files,
          failed: true,
          triedModels: picked ? [picked] : [],
        }))
      } else {
        // Drop the unanswered query from the view and put it back in the box to retry or edit.
        setTurns((current) => current.slice(0, -1))
        setQuery(text)
        setFiles(files)
      }
    } finally {
      setSending(false)
      queryBox.current?.focus()
    }
  }

  // Ask the last query again: with the picked model if it hasn't been queried with it yet, otherwise
  // with one the gateway chooses.
  const submitToAnotherModel = async () => {
    const last = turns.at(-1)
    if (!sessionId || !last || sending) return
    const tried = [last.modelName, ...(last.triedModels ?? [])]
    const next = picked && !tried.includes(picked) ? picked : null
    setError(null)
    setSending(true)
    updateLastTurn((turn) => ({ ...turn, pending: true }))
    try {
      const result = await requeryChat(session.apiKey, sessionId, next)
      setLastPicked(next === result.model_name)
      updateLastTurn((turn) => answered(turn, result))
    } catch (err) {
      setError(errorText(err, 'Asking another model failed.'))
      // The previous answer (if any) is still the session's answer.
      // Don't send the query to the picked model again if it was called and failed.
      const failedModel = next && queryKept(err) ? [next] : []
      updateLastTurn((turn) => ({ ...turn, pending: false, triedModels: [...(turn.triedModels ?? []), ...failedModel] }))
    } finally {
      setSending(false)
    }
  }

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    void submit()
  }

  // Enter submits; Shift+Enter starts a new line.
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault()
      void submit()
    }
  }

  const newChat = () => {
    setSessionId(null)
    setTurns([])
    setQuery('')
    setFiles([])
    setPicked('')
    setLastPicked(false)
    setError(null)
    queryBox.current?.focus()
  }

  const model = turns.findLast((turn) => turn.modelName)?.modelName
  const remembers = 'The gateway remembers this conversation until you start a new chat.'
  const intro = picked
    ? `Your queries go to ${picked}. ${remembers}`
    : model && !lastPicked
      ? `Answering with ${model}. ${remembers}`
      : `The gateway picks the cheapest suitable model for your ${model ? 'next' : 'first'} query and keeps it for the chat.`
  const canRequery = sessionId !== null && turns.length > 0 && !sending

  return (
    <section className="card wider chat">
      <div className="card-header">
        <h1>Chat</h1>
        <button type="button" className="secondary" onClick={newChat} disabled={sending || uploading}>
          New chat
        </button>
      </div>
      <p className="hint intro">{intro}</p>

      <div className="chat-response" aria-live="polite" aria-label="Responses">
        {turns.length === 0 && <p className="hint">Responses appear here.</p>}
        {turns.map((turn, index) => (
          <div key={index} className="chat-turn">
            <div className="chat-query">
              {turn.query}
              {turn.files.map((file) =>
                file.mime_type.startsWith('text/') ? (
                  <p key={file.file_name} className="chat-file-name">
                    Attached: {file.name}
                  </p>
                ) : (
                  <div key={file.file_name} className="chat-attachment">
                    <MediaFile
                      apiKey={session.apiKey}
                      url={chatFileUrl(file)}
                      mimeType={file.mime_type}
                      label={file.name}
                    />
                  </div>
                ),
              )}
            </div>
            {turn.pending ? (
              <p className="hint">
                {turn.response !== undefined || turn.failed ? 'Asking another model…' : 'Thinking…'} Images, audio and video can take a few minutes.
              </p>
            ) : turn.response !== undefined ? (
              <div className="chat-answer">
                {turn.mediaUrl && turn.mediaMimeType && (
                  <MediaFile
                    key={turn.mediaUrl}
                    apiKey={session.apiKey}
                    url={turn.mediaUrl}
                    mimeType={turn.mediaMimeType}
                    label={turn.query}
                  />
                )}
                <p className="chat-text">{turn.response}</p>
                <p className="chat-model">
                  Model: {turn.modelName}
                  {turn.triedModels?.length ? ` (also queried: ${turn.triedModels.join(', ')})` : null}
                </p>
              </div>
            ) : (
              turn.failed && <p className="hint">No answer: every suitable model failed. Pick another model and click Submit to another model.</p>
            )}
          </div>
        ))}
        <div ref={responseEnd} />
      </div>

      {error && <Alert kind="error">{error}</Alert>}

      <form onSubmit={onSubmit} className="chat-form">
        <div className="field chat-model-choice">
          <label htmlFor={modelId}>Model</label>
          <select
            id={modelId}
            aria-describedby={`${modelId}-help`}
            value={picked}
            disabled={sending}
            onChange={(e) => setPicked(e.target.value)}
          >
            <option value="">Automatic (the gateway chooses)</option>
            {models.map((m) => (
              <option key={m.id} value={m.model_name}>
                {m.model_name} – {m.model_types.join(', ')}
              </option>
            ))}
          </select>
          <p className="hint" id={`${modelId}-help`}>
            On Automatic, the gateway works out whether you want text, an image, audio or video, then uses the
            cheapest model for it. Pick a model to send your queries to that one instead. If a model fails, the
            gateway tries the next cheapest one.
          </p>
          {modelsError && <p className="hint">The model list couldn’t be loaded: {modelsError}</p>}
        </div>
        <div className="field">
          <label htmlFor={queryId}>Query</label>
          <textarea
            id={queryId}
            ref={queryBox}
            rows={3}
            value={query}
            placeholder="Ask anything…"
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <p className="hint">Enter to submit, Shift+Enter for a new line.</p>
        </div>
        <div className="field">
          <div className="chat-files">
            <input
              ref={fileInput}
              type="file"
              multiple
              hidden
              accept={FILE_TYPES}
              aria-label="Files to attach"
              onChange={(e) => void onFilesChosen(e)}
            />
            <button
              type="button"
              className="secondary"
              disabled={sending || uploading || files.length >= MAX_CHAT_FILES}
              onClick={() => fileInput.current?.click()}
            >
              {uploading ? 'Uploading…' : 'Attach files'}
            </button>
            {files.map((file) => (
              <span key={file.file_name} className="chat-file">
                {file.name}
                <button
                  type="button"
                  className="secondary"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => setFiles((current) => current.filter((f) => f.file_name !== file.file_name))}
                >
                  ×
                </button>
              </span>
            ))}
          </div>
          <p className="hint">
            Text, images (PNG, JPEG, WebP) or audio (MP3, WAV), up to {MAX_CHAT_FILES} files. To modify an image,
            attach it and describe the change; you can then keep asking for changes to the result.
          </p>
        </div>
        <div className="button-row">
          <button type="submit" disabled={sending || uploading || !query.trim()}>
            {sending ? 'Sending…' : 'Submit'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => void submitToAnotherModel()}
            disabled={!canRequery}
            title="Ask your last query again with a model that hasn't answered it yet"
          >
            Submit to another model
          </button>
        </div>
      </form>
    </section>
  )
}
