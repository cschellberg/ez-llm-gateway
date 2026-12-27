import { useEffect, useId, useRef, useState, type FormEvent } from 'react'
import { errorText, testLlmModel, type ModelInfo } from '../api.ts'

interface Props {
  /** The admin's own API key, for the gateway. */
  apiKey: string
  model: ModelInfo
  onClose: () => void
}

/** Popup that tries one model with the API key stored for its provider. */
export function TestModelDialog({ apiKey, model, onClose }: Props) {
  const titleId = useId()
  const dialog = useRef<HTMLDialogElement>(null)
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<{ successful: boolean; error: string | null } | null>(null)

  useEffect(() => {
    if (!dialog.current?.open) dialog.current?.showModal()
  }, [])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (testing) return
    setResult(null)
    setTesting(true)
    try {
      setResult(await testLlmModel(apiKey, model.id))
    } catch (err) {
      setResult({ successful: false, error: errorText(err, 'The test failed.') })
    } finally {
      setTesting(false)
    }
  }

  // A model that can answer with text is tested with text.
  const media = !model.model_types.includes('text')

  return (
    <dialog ref={dialog} className="card dialog" aria-labelledby={titleId} onClose={onClose}>
      <h2 id={titleId}>Test {model.model_name}</h2>
      <form onSubmit={(event) => void submit(event)}>
        <p className="hint">
          Submit sends the model a very simple query with the API key stored for {model.provider_name}.
          {media && ' It generates a real file, which the provider charges for and can take a few minutes.'}
        </p>
        <div role="status">
          {testing && <p className="hint">Testing…</p>}
          {result && (
            <>
              <p className={result.successful ? 'test-successful' : 'test-unsuccessful'}>
                {result.successful ? 'Successful' : 'Unsuccessful'}
              </p>
              {result.error && <p className="test-error">{result.error}</p>}
            </>
          )}
        </div>
        <div className="button-row">
          <button type="submit" disabled={testing}>
            Submit
          </button>
          <button type="button" className="secondary" onClick={() => dialog.current?.close()}>
            Close
          </button>
        </div>
      </form>
    </dialog>
  )
}
