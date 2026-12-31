import { useEffect, useState } from 'react'
import { errorText, listGatewayModels, removeGatewayModel, type ModelInfo } from '../api.ts'
import { Alert } from '../components.tsx'
import { navigate } from '../navigation.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function GatewayModelsPage() {
  return <AdminOnly title="Gateway models">{(session) => <GatewayModelsList session={session} />}</AdminOnly>
}

function GatewayModelsList({ session }: { session: Session }) {
  const [models, setModels] = useState<ModelInfo[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [message, setMessage] = useState<string | null>(null)
  const [removing, setRemoving] = useState<string | null>(null)

  useEffect(() => {
    let current = true
    listGatewayModels(session.apiKey)
      .then((result) => current && setModels(result))
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the gateway models failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey])

  const remove = async (modelName: string) => {
    setError(null)
    setMessage(null)
    setRemoving(modelName)
    try {
      await removeGatewayModel(session.apiKey, modelName)
      setModels((current) => current?.filter((model) => model.model_name !== modelName) ?? null)
      setMessage(`${modelName} was removed from the gateway.`)
    } catch (err) {
      setError(errorText(err, `Removing ${modelName} failed.`))
    } finally {
      setRemoving(null)
    }
  }

  return (
    <section className="card wide">
      <div className="card-header">
        <h1>Gateway models</h1>
        <button type="button" onClick={() => navigate('/admin/models/add')}>
          Add model
        </button>
      </div>
      {error && <Alert kind="error">{error}</Alert>}
      {message && <Alert kind="success">{message}</Alert>}
      {models === null && !error && <p className="hint">Loading…</p>}
      {models !== null && models.length === 0 && (
        <p className="hint">No models in the gateway yet. Use “Add model” to add one.</p>
      )}
      {models !== null && models.length > 0 && (
        <table className="table">
          <thead>
            <tr>
              <th scope="col">Model name</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {models.map((model) => (
              <tr key={model.id}>
                <td>
                  {model.model_name}
                  {model.status !== 'active' && <span className="badge">{model.status}</span>}
                </td>
                <td className="actions">
                  <button
                    type="button"
                    className="danger"
                    disabled={removing !== null}
                    aria-label={`Delete ${model.model_name}`}
                    onClick={() => void remove(model.model_name)}
                  >
                    {removing === model.model_name ? 'Deleting…' : 'Delete'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
