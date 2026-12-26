import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ApiError, errorText, getChatMedia, requeryChat, sendChat, type ChatResponse } from '../api.ts'
import { Alert } from '../components.tsx'
import { Link } from '../Link.tsx'
import { useSession, type Session } from '../session.ts'

interface Turn {
  query: string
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
  response: result.response,
  mediaUrl: result.media_url ?? undefined,
  mediaMimeType: result.media_mime_type ?? undefined,
  modelName: result.model_name,
  triedModels: result.queried_models.filter((name) => name !== result.model_name),
})

/** Shows a generated image, audio clip or video, with a link to save it. */
function MediaAnswer({ apiKey, url, mimeType, label }: { apiKey: string; url: string; mimeType: string; label: string }) {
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
  // The backend keeps the conversation (state graph checkpoints) for this session id.
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [query, setQuery] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const responseEnd = useRef<HTMLDivElement>(null)
  const queryBox = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    responseEnd.current?.scrollIntoView({ block: 'nearest' })
  }, [turns])

  const updateLastTurn = (update: (turn: Turn) => Turn) =>
    setTurns((current) => current.map((turn, index) => (index === current.length - 1 ? update(turn) : turn)))

  const submit = async () => {
    const text = query.trim()
    if (!text || sending) return
    // Chosen here rather than by the backend, so a failed first query can still be requeried.
    const id = sessionId ?? crypto.randomUUID().replaceAll('-', '')
    setSessionId(id)
    setError(null)
    setSending(true)
    setTurns((current) => [...current, { query: text, pending: true }])
    setQuery('')
    try {
      const result = await sendChat(session.apiKey, text, id)
      updateLastTurn((turn) => answered(turn, result))
    } catch (err) {
      setError(errorText(err, 'The query failed.'))
      if (queryKept(err)) {
        // The backend kept the query: show it as unanswered so it can go to another model.
        updateLastTurn((turn) => ({ query: turn.query, failed: true }))
      } else {
        // Drop the unanswered query from the view and put it back in the box to retry or edit.
        setTurns((current) => current.slice(0, -1))
        setQuery(text)
      }
    } finally {
      setSending(false)
      queryBox.current?.focus()
    }
  }

  // Ask the last query again with a model that hasn't been queried with it yet.
  const submitToAnotherModel = async () => {
    const last = turns.at(-1)
    if (!sessionId || !last || sending) return
    setError(null)
    setSending(true)
    updateLastTurn((turn) => ({ ...turn, pending: true }))
    try {
      const result = await requeryChat(session.apiKey, sessionId)
      updateLastTurn((turn) => answered(turn, result))
    } catch (err) {
      setError(errorText(err, 'Asking another model failed.'))
      // The previous answer (if any) is still the session's answer.
      updateLastTurn((turn) => ({ ...turn, pending: false }))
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
    setError(null)
    queryBox.current?.focus()
  }

  const model = turns.findLast((turn) => turn.modelName)?.modelName
  const canRequery = sessionId !== null && turns.length > 0 && !sending

  return (
    <section className="card wider chat">
      <div className="card-header">
        <h1>Chat</h1>
        <button type="button" className="secondary" onClick={newChat} disabled={sending}>
          New chat
        </button>
      </div>
      <p className="hint intro">
        {model
          ? `Answering with ${model}. The gateway remembers this conversation until you start a new chat.`
          : 'The gateway picks the cheapest suitable model for your first query and keeps it for the chat.'}
      </p>

      <div className="chat-response" aria-live="polite" aria-label="Responses">
        {turns.length === 0 && <p className="hint">Responses appear here.</p>}
        {turns.map((turn, index) => (
          <div key={index} className="chat-turn">
            <p className="chat-query">{turn.query}</p>
            {turn.pending ? (
              <p className="hint">
                {turn.response !== undefined || turn.failed ? 'Asking another model…' : 'Thinking…'} Images, audio and video can take a few minutes.
              </p>
            ) : turn.response !== undefined ? (
              <div className="chat-answer">
                {turn.mediaUrl && turn.mediaMimeType && (
                  <MediaAnswer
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
              turn.failed && <p className="hint">No answer. Try Submit to another model.</p>
            )}
          </div>
        ))}
        <div ref={responseEnd} />
      </div>

      {error && <Alert kind="error">{error}</Alert>}

      <form onSubmit={onSubmit} className="chat-form">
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
        <div className="button-row">
          <button type="submit" disabled={sending || !query.trim()}>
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
