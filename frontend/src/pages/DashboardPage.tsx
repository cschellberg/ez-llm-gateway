import { useEffect, useMemo, useRef, useState } from 'react'
import {
  errorText,
  listGatewayErrors,
  listGatewayMetrics,
  sendGatewayReport,
  type GatewayError,
  type GatewayModelMetrics,
  type Period,
} from '../api.ts'
import { Alert, Field } from '../components.tsx'
import { formatPrice } from '../pricing.ts'
import type { Session } from '../session.ts'
import { AdminOnly } from './admin.tsx'

export function DashboardPage() {
  return <AdminOnly title="Dashboard">{(session) => <Dashboard session={session} />}</AdminOnly>
}

/** The time as a datetime-local field's value (YYYY-MM-DDTHH:MM), in local time. */
function dateTimeValue(date: Date): string {
  const pad = (n: number, length = 2) => String(n).padStart(length, '0')
  return `${pad(date.getFullYear(), 4)}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

function midnightValue(): string {
  const midnight = new Date()
  midnight.setHours(0, 0, 0, 0)
  return dateTimeValue(midnight)
}

/** From the start to the end of the end's minute (local time); null if the fields don't make a period. */
function toPeriod(startValue: string, endValue: string): Period | null {
  // Without a time zone, these are parsed as local time.
  const start = new Date(startValue)
  const end = new Date(endValue)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || start > end) return null
  end.setMinutes(end.getMinutes() + 1)
  return { start, end }
}

function Dashboard({ session }: { session: Session }) {
  const [startDate, setStartDate] = useState(midnightValue)
  const [endDate, setEndDate] = useState(() => dateTimeValue(new Date()))
  // Until the admin sets the end, it is the current time and Refresh moves it on.
  const [endChosen, setEndChosen] = useState(false)
  const period = useMemo(() => toPeriod(startDate, endDate), [startDate, endDate])
  const [metrics, setMetrics] = useState<GatewayModelMetrics[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [reload, setReload] = useState(0)
  // The model whose errors are shown in the table at the bottom (null = hidden).
  const [errorsModel, setErrorsModel] = useState<string | null>(null)
  const [errors, setErrors] = useState<GatewayError[] | null>(null)
  const [errorsError, setErrorsError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const [report, setReport] = useState<{ kind: 'success' | 'error'; text: string } | null>(null)
  const errorsSection = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (period === null) return
    let current = true
    listGatewayMetrics(session.apiKey, period)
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
  }, [session.apiKey, period, reload])

  useEffect(() => {
    if (errorsModel === null || period === null) return
    let current = true
    listGatewayErrors(session.apiKey, errorsModel, period)
      .then((result) => {
        if (!current) return
        setErrors(result)
        setErrorsError(null)
      })
      .catch((err: unknown) => current && setErrorsError(errorText(err, 'Loading the errors failed.')))
    return () => {
      current = false
    }
  }, [session.apiKey, errorsModel, period, reload])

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
    if (!endChosen) setEndDate(dateTimeValue(new Date()))
    setReload((n) => n + 1)
  }

  const sendReport = async () => {
    if (period === null) return
    setSending(true)
    setReport(null)
    try {
      const { email } = await sendGatewayReport(session.apiKey, period)
      setReport({ kind: 'success', text: `Report sent to ${email}.` })
    } catch (err) {
      setReport({ kind: 'error', text: errorText(err, 'Sending the report failed.') })
    } finally {
      setSending(false)
    }
  }

  return (
    <section className="card wider">
      <div className="card-header">
        <h1>Dashboard</h1>
        <div className="row-actions">
          <button
            type="button"
            className="secondary"
            onClick={sendReport}
            disabled={sending || period === null || !metrics?.length}
          >
            {sending ? 'Sending…' : 'Send report'}
          </button>
          <button type="button" className="secondary" onClick={refresh} disabled={loading || period === null}>
            {loading ? 'Refreshing…' : 'Refresh'}
          </button>
        </div>
      </div>
      <p className="hint intro">
        Invocations of each gateway model through the chat, from the start date to the end date (your local
        time). Until you change the end date, Refresh moves it to the current time. Cost is the cost of the tokens used in that period (“—” if the model's price is unknown).
      </p>
      <div className="field-row period">
        <Field
          label="Start date"
          type="datetime-local"
          value={startDate}
          onChange={(e) => setStartDate(e.target.value)}
        />
        <Field
          label="End date"
          type="datetime-local"
          value={endDate}
          onChange={(e) => {
            setEndDate(e.target.value)
            setEndChosen(true)
          }}
        />
      </div>
      {period === null && <Alert kind="error">Choose a start date and an end date that isn’t before it.</Alert>}
      {error && <Alert kind="error">{error}</Alert>}
      {report && <Alert kind={report.kind}>{report.text}</Alert>}
      {metrics === null && !error && period !== null && <p className="hint">Loading…</p>}
      {period !== null && metrics !== null && metrics.length === 0 && <p className="hint">No models in the gateway yet.</p>}
      {period !== null && metrics !== null && metrics.length > 0 && (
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
                  Cost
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
                  <td className="num" title={row.cost === null ? 'A price of this model is unknown' : undefined}>
                    {formatPrice(row.cost)}
                  </td>
                  <td className="nowrap">
                    {row.failed_invocations > 0 ? (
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
      {errorsModel !== null && period !== null && (
        <div className="errors-section" ref={errorsSection}>
          <div className="card-header">
            <h2>Errors: {errorsModel}</h2>
            <button type="button" className="secondary" onClick={() => setErrorsModel(null)}>
              Close
            </button>
          </div>
          {errorsError && <Alert kind="error">{errorsError}</Alert>}
          {errors === null && !errorsError && <p className="hint">Loading…</p>}
          {errors !== null && errors.length === 0 && <p className="hint">No errors in this period.</p>}
          {errors !== null && errors.length > 0 && (
            <div className="table-scroll">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Error</th>
                    <th scope="col" className="num">
                      Count
                    </th>
                    <th scope="col">Last time</th>
                  </tr>
                </thead>
                <tbody>
                  {errors.map((row) => (
                    <tr key={row.error ?? ''}>
                      <td className="error-message">{row.error ?? 'No error message'}</td>
                      <td className="num">{row.count.toLocaleString()}</td>
                      <td className="nowrap">{new Date(row.last_at).toLocaleString()}</td>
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
