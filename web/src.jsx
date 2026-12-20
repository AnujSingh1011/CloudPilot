import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  ArrowUpRight,
  Box,
  Check,
  ChevronRight,
  CircleCheck,
  CircleStop,
  Cloud,
  ExternalLink,
  FileClock,
  FlaskConical,
  GitBranch,
  History,
  LayoutDashboard,
  Monitor,
  Plus,
  Rocket,
  RotateCcw,
  ShieldCheck,
  TriangleAlert,
  X,
} from 'lucide-react'
import '@fontsource-variable/inter'
import './style.css'

const clock = (t) => new Date(t * 1000).toLocaleTimeString('en-GB')
const percent = (n) => (n * 100).toFixed(1) + '%'
const color = (kind) =>
  ['Rolled back', 'Aborted'].includes(kind)
    ? 'orange'
    : ['Ready', 'Promoted'].includes(kind)
      ? 'green'
      : 'blue'

function Stack() {
  return (
    <svg viewBox="0 0 240 156" width="240" aria-hidden="true">
      <defs>
        <linearGradient id="face" x1="0" x2="1" y1="0" y2="1">
          <stop stopColor="#80aaff" />
          <stop offset="1" stopColor="#2450eb" />
        </linearGradient>
        <linearGradient id="edge">
          <stop stopColor="#4075f8" />
          <stop offset=".5" stopColor="#2554e6" />
          <stop offset="1" stopColor="#123cb6" />
        </linearGradient>
      </defs>
      <g fill="none" stroke="#99b8fa" strokeWidth="1.2" strokeDasharray="4 4">
        <path d="M0 42l80 40M155 80l85 43M0 125l80-42M155 80l85-43" />
      </g>
      {[56, 28, 0].map((y, i) => (
        <g
          key={y}
          transform={'translate(48 ' + (y + 6) + ')'}
          opacity={[0.4, 0.72, 1][i]}
        >
          <path
            d="M5 36V48Q5 52 12 55L65 82Q72 86 79 82L132 55Q139 52 139 48V36Z"
            fill="url(#edge)"
          />
          <path
            d="M10 31L65 4Q72 0 79 4L134 31Q144 36 134 41L79 69Q72 73 65 69L10 41Q0 36 10 31"
            fill="url(#face)"
            stroke="#bfdaff"
          />
          {[0, 1, 2].map((n) => (
            <circle
              key={n}
              cx={21 + 7 * n}
              cy={52 + 3.5 * n}
              r="1.65"
              fill="white"
            />
          ))}
        </g>
      ))}
      <path
        d="M100 46C85 41 94 31 104 31C110 19 135 23 137 34C153 35 153 47 136 47H103Z"
        fill="white"
      />
    </svg>
  )
}

function Traffic({ samples }) {
  const last = samples.at(-1)
  const [focus, setFocus] = useState(null)
  const point = samples[focus] || last
  const path = (key) =>
    samples
      .map(
        (s, i) =>
          (i ? 'L' : 'M') + (i * 600) / 59 + ' ' + (162 - s[key] * 0.72),
      )
      .join(' ')
  return (
    <section className="chart card">
      <div className="row">
        <h2>Request traffic</h2>
        <span className="muted">Last 60 seconds</span>
      </div>
      <div className="legend">
        {['stable', 'canary', 'errors'].map((k) => (
          <span key={k}>
            <i className={k} />
            {k} <b>{point[k]}</b>
          </span>
        ))}
        <small>{focus === null ? 'req/s' : clock(point.at)}</small>
      </div>
      <div className="graph">
        <div className="axis">
          {[200, 150, 100, 50, 0].map((n) => (
            <small key={n}>{n}</small>
          ))}
        </div>
        <svg
          viewBox="0 0 600 162"
          preserveAspectRatio="none"
          role="img"
          aria-label="Simulated requests per second by version"
          onPointerLeave={() => setFocus(null)}
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            setFocus(Math.round(((e.clientX - r.left) / r.width) * 59))
          }}
        >
          {[18, 54, 90, 126, 162].map((y) => (
            <path
              key={y}
              stroke="#e4e9f1"
              strokeDasharray="4 4"
              d={'M0 ' + y + 'h600'}
            />
          ))}
          {['stable', 'canary', 'errors'].map((key, i) => {
            const stroke = ['#3569ed', '#9561ed', '#ee7836'][i]
            return (
              <g key={key}>
                <linearGradient id={key} x1="0" y1="0" x2="0" y2="1">
                  <stop stopColor={stroke} stopOpacity=".19" />
                  <stop offset="1" stopColor={stroke} stopOpacity=".01" />
                </linearGradient>
                <path
                  d={path(key) + ' L600 162 H0 Z'}
                  fill={'url(#' + key + ')'}
                />
                {samples.some((s) => s[key]) && (
                  <path
                    d={path(key)}
                    fill="none"
                    stroke={stroke}
                    strokeWidth="2.4"
                    strokeLinejoin="round"
                    vectorEffect="non-scaling-stroke"
                  />
                )}
              </g>
            )
          })}
          {focus !== null && (
            <path
              d={'M' + (focus * 600) / 59 + ' 0v162'}
              stroke="#8894ad"
              strokeDasharray="4 3"
            />
          )}
        </svg>
        <div className="labels">
          {['60s', '45s', '30s', '15s', 'Now'].map((v) => (
            <small key={v}>{v}</small>
          ))}
        </div>
      </div>
    </section>
  )
}

function Events({ events }) {
  return (
    <section className="card events">
      <div className="row">
        <h2>Activity</h2>
        <Activity size={18} />
      </div>
      <div className="log">
        {events.map((e, i) => {
          const Icon =
            color(e.kind) === 'green'
              ? CircleCheck
              : color(e.kind) === 'orange'
                ? RotateCcw
                : GitBranch
          return (
            <div className="entry" key={i}>
              <span className={'bubble ' + color(e.kind)}>
                <Icon size={16} />
              </span>
              <div>
                <strong>{e.kind}</strong>
                <time>{clock(e.at)}</time>
                <p>{e.message}</p>
              </div>
            </div>
          )
        })}
      </div>
    </section>
  )
}

function HistoryTable({ history }) {
  return (
    <section className="card history">
      <h2>Release history</h2>
      {!history.length ? (
        <div className="empty">
          <FileClock />
          <strong>No completed releases</strong>
          <p>Start a canary to see its outcome here.</p>
        </div>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {[
                  'Version',
                  'Scenario',
                  'Started',
                  'Duration',
                  'Final stage',
                  'Stage errors',
                  'Outcome',
                ].map((h) => (
                  <th key={h}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {history.map((r) => (
                <tr key={r.version}>
                  <td>
                    <b>{r.version}</b>
                  </td>
                  <td>{r.scenario}</td>
                  <td>{clock(r.started)}</td>
                  <td>{r.finished - r.started}s</td>
                  <td>{r.weight}%</td>
                  <td>{r.requests ? percent(r.errors / r.requests) : '—'}</td>
                  <td>
                    <span className={'pill ' + color(r.status)}>
                      {r.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function Dialog({ mode, close, data, send, busy }) {
  const ref = useRef(null)
  const [scenario, setScenario] = useState('healthy')
  const policy = data.policy
  useEffect(() => {
    ref.current.showModal()
  }, [])
  return (
    <dialog ref={ref} onCancel={close} aria-labelledby="title">
      <div className="row">
        <h2 id="title">
          {mode === 'policy' ? 'Rollout policy' : 'New release · ' + data.next}
        </h2>
        <button aria-label="Close" onClick={close}>
          <X size={18} />
        </button>
      </div>
      {mode === 'policy' ? (
        <>
          <p>
            CloudPilot sends {policy.weights.join('%, then ')}% of simulated
            requests to the candidate.
          </p>
          <p>
            Each stage runs for at least {policy.seconds} seconds and needs{' '}
            {policy.min_samples} candidate requests. If more than{' '}
            {policy.max_error * 100}% fail in that stage, traffic returns to the
            stable version.
          </p>
          <p>
            Passing the final stage promotes the candidate. Restarting the lab
            clears its history.
          </p>
        </>
      ) : (
        <>
          <p>Choose how the simulated checkout service behaves.</p>
          {['healthy', 'faulty'].map((s, i) => (
            <button
              key={s}
              className={'choice ' + (scenario === s ? 'picked' : '')}
              aria-pressed={scenario === s}
              onClick={() => setScenario(s)}
            >
              {i ? <TriangleAlert size={20} /> : <CircleCheck size={20} />}
              <span>
                <strong>{i ? 'Faulty release' : 'Healthy release'}</strong>
                <small>
                  {i
                    ? 'Fails 1 in 4 requests at 50% traffic.'
                    : 'Passes every stage and becomes stable.'}
                </small>
              </span>
              {scenario === s && <Check size={18} />}
            </button>
          ))}
          <button
            className="primary launch"
            disabled={busy || !!data.active}
            onClick={() => send('/api/releases', { scenario })}
          >
            <Rocket size={16} />
            Start canary
          </button>
        </>
      )}
    </dialog>
  )
}

function App() {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const [offline, setOffline] = useState(false)
  const [mode, setMode] = useState('')
  const [page, setPage] = useState('Overview')
  const [busy, setBusy] = useState(false)
  const revision = useRef(0)
  useEffect(() => {
    let stopped = false,
      timer
    async function poll() {
      const id = revision.current
      try {
        const response = await fetch('/api/state', {
          cache: 'no-store',
          signal: AbortSignal.timeout(4000),
        })
        if (!response.ok) throw Error()
        const value = await response.json()
        if (!stopped && id === revision.current) {
          setData(value)
          setOffline(false)
        }
      } catch {
        if (!stopped) setOffline(true)
      }
      if (!stopped) timer = setTimeout(poll, 1000)
    }
    poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [])
  async function send(path, body) {
    setBusy(true)
    setError('')
    try {
      const response = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(5000),
      })
      const result = await response.json()
      if (!response.ok) throw Error(result.detail || 'Release action failed.')
      revision.current++
      setData(result)
      setPage('Overview')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
      setMode('')
    }
  }
  if (!data)
    return (
      <main>
        {offline ? 'Waiting for the local API…' : 'Loading CloudPilot…'}
      </main>
    )
  const { active, history, policy, stable, events, samples } = data
  const split = active?.weight || 0
  const latest = history[0]
  return (
    <>
      <header>
        <div className="wrap">
          <div className="brand">
            <span>
              <Cloud size={24} strokeWidth={2.4} />
            </span>
            CloudPilot
          </div>
          <nav>
            {['Overview', 'Releases'].map((name, i) => (
              <button
                key={name}
                className={page === name ? 'current' : ''}
                onClick={() => setPage(name)}
              >
                {i ? <History size={17} /> : <LayoutDashboard size={17} />}
                {name}
              </button>
            ))}
          </nav>
          <div className="tools">
            <span>
              <Monitor size={15} />
              Local lab
            </span>
            <a href="/docs" target="_blank" rel="noreferrer">
              API docs <ArrowUpRight size={15} />
            </a>
          </div>
        </div>
      </header>
      <main className="wrap">
        <div className="row heading">
          <div>
            <h1>{page === 'Overview' ? 'Release overview' : 'Releases'}</h1>
            <p>
              {page === 'Overview'
                ? 'Monitor canary deployments with simulated traffic.'
                : 'The last 50 completed releases in this session.'}
            </p>
          </div>
          {active ? (
            <button
              className="stop"
              disabled={busy || offline}
              onClick={() => send('/api/releases/' + active.version + '/abort')}
            >
              <CircleStop size={17} />
              Abort release
            </button>
          ) : (
            <button
              className="primary"
              disabled={busy || offline}
              onClick={() => setMode('new')}
            >
              <Plus size={18} />
              New release
            </button>
          )}
        </div>
        {(offline || error) && (
          <p role="alert">
            {offline ? 'Connection lost. Showing the last known state.' : error}
          </p>
        )}
        {page === 'Overview' && (
          <>
            <div className="topgrid">
              <section className="card service">
                <div className="art">
                  <Stack />
                </div>
                <div className="serviceText">
                  <div className="eyebrow">
                    <Box size={16} />
                    Service
                  </div>
                  <h2>checkout-api</h2>
                  <span
                    className={
                      'pill ' + (offline ? 'orange' : active ? 'blue' : 'green')
                    }
                  >
                    <i />
                    {offline
                      ? 'Disconnected'
                      : active
                        ? 'Canary running'
                        : 'Stable'}
                  </span>
                  <div className="versions">
                    <div>
                      Stable version<b>{stable}</b>
                    </div>
                    <div>
                      Candidate<b>{active?.version || '—'}</b>
                    </div>
                  </div>
                </div>
              </section>
              <section className="card distribution">
                <div className="row">
                  <h2>Traffic split</h2>
                  <button className="policy" onClick={() => setMode('policy')}>
                    <ShieldCheck size={16} />
                    Policy
                    <ChevronRight size={14} />
                  </button>
                </div>
                <div className="row numbers">
                  <div>
                    <i className="stable" />
                    Stable <b>{100 - split}%</b>
                  </div>
                  <div>
                    <i className="canary" />
                    Canary <b>{split}%</b>
                  </div>
                </div>
                <div className="meter">
                  <div style={{ width: 100 - split + '%' }} />
                </div>
                {active ? (
                  <div className="stage">
                    <strong>
                      Stage {active.stage + 1} of {policy.weights.length} ·{' '}
                      {active.elapsed}/{policy.seconds}s
                    </strong>
                    <span>
                      {active.requests
                        ? percent(active.errors / active.requests)
                        : '—'}{' '}
                      errors
                    </span>
                  </div>
                ) : (
                  <div className="note">
                    {latest ? (
                      <>
                        <RotateCcw size={16} />
                        {events[0].message}
                      </>
                    ) : (
                      <>
                        <GitBranch size={16} />
                        Ready for a new canary release
                      </>
                    )}
                  </div>
                )}
              </section>
            </div>
            <div className="bottomgrid">
              <Traffic samples={samples} />
              <Events events={events} />
            </div>
          </>
        )}
        {(page === 'Releases' || history.length > 0) && (
          <HistoryTable history={history} />
        )}
        <footer>
          <FlaskConical size={15} />
          Local simulation · No cloud resources connected
          <a href="/metrics" target="_blank" rel="noreferrer">
            Prometheus metrics <ExternalLink size={13} />
          </a>
        </footer>
      </main>
      {mode && (
        <Dialog {...{ mode, data, send, busy }} close={() => setMode('')} />
      )}
    </>
  )
}
createRoot(document.getElementById('root')).render(<App />)
