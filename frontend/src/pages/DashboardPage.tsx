import { useEffect, useRef, useState } from 'react'
import {
  errorText,
  listGatewayErrors,
  listGatewayMetrics,
  type GatewayError,
  type GatewayModelMetrics,
} from '../api.ts'
import { Alert } from '../components.tsx'
import { formatPrice } from '../pricing.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function DashboardPage() {
  return <AdminOnly title="Dashboard">{(session) => <Dashboard session={session} />}</AdminOnly>
}

function Dashboard({ session }: { session: Session }) {
  const [metrics, setMetrics] = useState<GatewayModelMetrics[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)
  // The model whose errors are shown in the table at the bottom (null = hidden).
  const [errorsModel, setErrorsModel] = useState<string | null>(null)
  const [errors, setErrors] = useState<GatewayError[] | null>(null)
  const [errorsError, setErrorsError] = useState<string | null>(null)
  const errorsSection = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let current = true
    // The daily cost counts from 12 AM in the browser's local time.
    const midnight = new Date()
    midnight.setHours(0, 0, 0, 0)
    listGatewayMetrics(session.apiKey, midnight)
      .then((result) => {
        if (!current) return
        setMetrics(result)
        setError(null)
      })
      .catch((err: unknown) => current && setError(errorText(err, 'Loading the dashboard failed.')))
      .finally(() => current && setLoading(false))
    return () => {
      current = false
    }
  }, [session.apiKey, reload])

  useEffect(() => {
    if (errorsModel === null) return
    let current = true
    listGatewayErrors(session.apiKey, errorsModel)
      .then((result) => {
        if (!current) return
        setErrors(result)
        setErrorsError(null)
      })
      .catch((err: unknown) => current && setErrorsError(errorText(err, 'Loading the errors failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey, errorsModel, reload])

  useEffect(() => {
    if (errorsModel !== null) errorsSection.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [errorsModel])

  const viewErrors = (modelName: string) => {
    setErrors(null)
    setErrorsError(null)
    setErrorsModel(modelName)
  }

  const refresh = () => {
    setLoading(true)
    setReload((n) => n + 1)
  }

  return (
    <section className="card wider">
      <div className="card-header">
        <h1>Dashboard</h1>
        <button type="button" className="secondary" onClick={refresh} disabled={loading}>
          {loading ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>
      <p className="hint intro">Invocations of each gateway model through the chat. Daily cost is the cost of the tokens used since 12 AM local time (“—” if the model's price is unknown).</p>
      {error && <Alert kind="error">{error}</Alert>}
      {metrics === null && !error && <p className="hint">Loading…</p>}
      {metrics !== null && metrics.length === 0 && <p className="hint">No models in the gateway yet.</p>}
      {metrics !== null && metrics.length > 0 && (
        <div className="table-scroll">
          <table className="table">
            <thead>
              <tr>
                <th scope="col">Model name</th>
                <th scope="col" className="num">
                  Successful invocations
                </th>
                <th scope="col" className="num">
                  Failed invocations
                </th>
                <th scope="col" className="num">
                  Daily cost
                </th>
                <th scope="col">Errors</th>
              </tr>
            </thead>
            <tbody>
              {metrics.map((row) => (
                <tr key={row.model_name}>
                  <td>{row.model_name}</td>
                  <td className="num">{row.successful_invocations.toLocaleString()}</td>
                  <td className={row.failed_invocations > 0 ? 'num failed' : 'num'}>
                    {row.failed_invocations.toLocaleString()}
                  </td>
                  <td className="num" title={row.daily_cost === null ? 'A price of this model is unknown' : undefined}>
                    {formatPrice(row.daily_cost)}
                  </td>
                  <td className="nowrap">
                    {row.error_count > 0 ? (
                      <button
                        type="button"
                        className="secondary"
                        aria-label={`View errors of ${row.model_name}`}
                        onClick={() => viewErrors(row.model_name)}
                      >
                        View errors
                      </button>
                    ) : (
                      <span className="hint">none</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {errorsModel !== null && (
        <div className="errors-section" ref={errorsSection}>
          <div className="card-header">
            <h2>Errors: {errorsModel}</h2>
            <button type="button" className="secondary" onClick={() => setErrorsModel(null)}>
              Close
            </button>
          </div>
          {errorsError && <Alert kind="error">{errorsError}</Alert>}
          {errors === null && !errorsError && <p className="hint">Loading…</p>}
          {errors !== null && errors.length === 0 && <p className="hint">No errors recorded.</p>}
          {errors !== null && errors.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Time</th>
                    <th scope="col">Error</th>
                  </tr>
                </thead>
                <tbody>
                  {errors.map((row) => (
                    <tr key={row.id}>
                      <td className="nowrap">{new Date(row.created_at).toLocaleString()}</td>
                      <td className="error-message">{row.error_message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
