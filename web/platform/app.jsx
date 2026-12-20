import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  ArrowUpRight,
  Box,
  Boxes,
  Check,
  CircleAlert,
  Clock3,
  ExternalLink,
  FlaskConical,
  Github,
  LayoutDashboard,
  LoaderCircle,
  Plus,
  Rocket,
  RotateCcw,
  ShieldCheck,
  Trash2,
  X,
} from 'lucide-react'
import {
  ActivityLog,
  Environments,
  Health,
  Reliability,
  Status,
  Traffic,
  appName,
  grafana,
  money,
  time,
} from './overview'
import '@fontsource-variable/inter'
import './platform.css'
import { api, SignIn, Security } from './security'
import { LogOut } from 'lucide-react'

const tabs = {
  Overview: LayoutDashboard,
  Environments: Boxes,
  Activity: Clock3,
  Reliability: Activity,
  Security: ShieldCheck,
}
const repo = 'https://github.com/AnujSingh1011/CloudPilot'
const titles = {
  deploy: 'Deploy service',
  update: 'Update environment',
  detail: 'Environment details',
  delete: 'Delete environment?',
  rollback: 'Roll back environment?',
  drill: 'Run recovery drill?',
  report: 'Recovery report',
  event: 'Activity details',
}
const labels = {
  deploy: 'Deploy service',
  update: 'Apply update',
  delete: 'Delete environment',
  rollback: 'Roll back',
  drill: 'Start drill',
}

function Details({ rows }) {
  return (
    <dl>
      {rows.map(([k, v]) => (
        <div className="split" key={k}>
          <dt>{k}</dt>
          <dd>{v ?? '—'}</dd>
        </div>
      ))}
    </dl>
  )
}
function Dialog({ modal, open, close, send, disabled, links, data }) {
  const ref = useRef(null)
  const { kind, row, entry, report } = modal
  const [version, setVersion] = useState(row?.spec.version || 'v2')
  const [replicas, setReplicas] = useState(row?.spec.replicas || 1)
  const [name, setName] = useState(row?.name || '')
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const editing = ['deploy', 'update'].includes(kind)
  const lab = version === 'local'
  const move = (next) => open({ kind: next, row })
  const link = links?.[name]
  const role = data.identity.role
  const owner = role === 'owner'
  const [project, setProject] = useState(
    row?.project || (row ? 'core' : data.projects[0]?.name || 'core'),
  )
  const selected = data.projects.find((p) => p.name === project)
  const review =
    (!owner || selected?.protected) && ['deploy', 'update', 'rollback', 'delete'].includes(kind)
  async function access() {
    setSending(true)
    try {
      await send({ action: link ? 'disconnect' : 'connect', name, project, revision: row.revision })
      close()
    } catch (e) {
      setError(e.message)
      setSending(false)
    }
  }
  useEffect(() => {
    ref.current.showModal()
    return () => ref.current?.close()
  }, [])
  async function submit(e) {
    e.preventDefault()
    if (!labels[kind] || disabled || sending) return
    setSending(true)
    try {
      await send({
        action: kind,
        project,
        name,
        revision: row?.revision || '',
        spec: editing ? { version, replicas } : null,
      })
      close()
    } catch (e) {
      setError(e.message)
      setSending(false)
    }
  }
  return (
    <dialog ref={ref} aria-labelledby="modal-title" onCancel={close}>
      <form onSubmit={submit}>
        <div className="split">
          <h2 id="modal-title">{titles[kind]}</h2>
          <button type="button" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {editing && (
          <>
            {kind === 'deploy' ? (
              <>
                <label>
                  Project
                  <select
                    value={project}
                    onChange={(e) => {
                      setProject(e.target.value)
                      setReplicas(1)
                    }}
                  >
                    {data.projects.map((p) => (
                      <option key={p.name} value={p.name}>
                        {p.name} · {p.team} · {p.protected ? 'protected' : 'standard'}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Environment name
                  <input
                    required
                    autoFocus
                    minLength="2"
                    maxLength="24"
                    pattern="[a-z][a-z0-9\-]{0,22}[a-z0-9]"
                    placeholder="e.g. payments-qa"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                  />
                </label>
                <div className="hint">cloudpilot-dev-{name || '…'} · local Kind namespace</div>
                <p>Service template</p>
                <div className="templates">
                  {[false, true].map((isLab) => (
                    <button
                      type="button"
                      key={String(isLab)}
                      aria-pressed={isLab === lab}
                      onClick={() => {
                        setVersion(isLab ? 'local' : 'v2')
                        setReplicas(1)
                      }}
                    >
                      {isLab ? <FlaskConical /> : <Box />}
                      {isLab ? 'Release Lab' : 'Checkout API'}
                      {isLab === lab && <Check />}
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p>
                Update <b>{name}</b> in its existing namespace.
              </p>
            )}
            <div className="templates">
              <label>
                Version
                <select value={version} disabled={lab} onChange={(e) => setVersion(e.target.value)}>
                  {lab ? (
                    <option>local</option>
                  ) : (
                    <>
                      <option>v1</option>
                      <option>v2</option>
                    </>
                  )}
                </select>
              </label>
              <label>
                Replicas
                <select
                  value={replicas}
                  disabled={lab}
                  onChange={(e) => setReplicas(Number(e.target.value))}
                >
                  {[1, 2, 3]
                    .filter((n) => n <= (selected?.cap || 1))
                    .map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                </select>
              </label>
            </div>
            <p className="explain">
              <ShieldCheck />
              Uses a preloaded image and an internal service. Environments stay on this computer
              until deleted.
            </p>
          </>
        )}
        {kind === 'detail' && (
          <>
            <Details
              rows={[
                ['Environment', row.name],
                ['Project', row.protected ? 'GitOps' : project],
                ['Service', appName(version)],
                ['Status', <Status value={row.status} />],
                ['Namespace', row.namespace],
                ['Version', version],
                ['Ready replicas', (row.ready ?? '—') + ' / ' + replicas],
                ['OpenCost · 1h', money(row.cost) + ' simulated'],
                ['Created', time(row.created)],
              ]}
            />
            {row.protected ? (
              <>
                <p>Argo CD manages this checkout. Changes go through GitOps.</p>
                <div className="buttons">
                  <a
                    href={repo + '/tree/cloudpilot-deploy/manifests'}
                    target="_blank"
                    rel="noreferrer"
                  >
                    Manifests <ArrowUpRight />
                  </a>
                  <a className="button" href={grafana} target="_blank" rel="noreferrer">
                    Grafana <ExternalLink />
                  </a>
                </div>
              </>
            ) : ['viewer', 'reviewer'].includes(role) ? (
              <p>Your role can inspect this environment.</p>
            ) : (
              <>
                <p>
                  Internal endpoint <code>workload.{row.namespace}.svc:80</code>
                </p>
                {owner && (
                  <div className="buttons">
                    {link && (
                      <a
                        className="button primary"
                        href={link.url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        Open {lab ? 'lab' : 'API docs'}
                        <ExternalLink />
                      </a>
                    )}
                    <button
                      type="button"
                      className="button"
                      disabled={sending || disabled || !row.verified}
                      onClick={access}
                    >
                      {link ? 'Stop local access' : 'Connect locally · 10 min'}
                    </button>
                  </div>
                )}
                <div className="buttons">
                  <button
                    type="button"
                    className="dangerText"
                    disabled={disabled}
                    onClick={() => move('delete')}
                  >
                    <Trash2 />
                    Delete
                  </button>
                  {row.previous && (
                    <button
                      type="button"
                      className="button"
                      disabled={disabled}
                      onClick={() => move('rollback')}
                    >
                      <RotateCcw />
                      Roll back
                    </button>
                  )}
                  {!lab && (
                    <button
                      type="button"
                      className="button primary"
                      disabled={disabled}
                      onClick={() => move('update')}
                    >
                      Update
                    </button>
                  )}
                </div>
              </>
            )}
          </>
        )}
        {kind === 'drill' && (
          <>
            <p>
              Start three temporary checkout pods, send 20 quotes per second for one minute and
              remove a pod under load.
            </p>
            <Details
              rows={[
                ['Success target', '≥ 99.5%'],
                ['Latency p95', '< 250 ms'],
                ['Recovery', '≤ 30 seconds'],
              ]}
            />
            <p>
              The drill cleans up its own namespace. Results appear in Reliability. Other platform
              actions wait until it finishes.
            </p>
          </>
        )}
        {kind === 'rollback' && (
          <p>
            Restore <b>{name}</b> to {row.previous.version} with {row.previous.replicas} replica(s).
            Kubernetes will verify the rollout before marking it successful.
          </p>
        )}
        {kind === 'delete' && (
          <p>
            This removes <b>{row.namespace}</b> and all resources inside it. The activity record
            will remain.
          </p>
        )}
        {kind === 'event' && (
          <>
            <Details
              rows={[
                ['Action', entry.action],
                ['Project', entry.project || 'core'],
                ['Requested by', entry.actor || 'Local operator'],
                ['Reviewed by', entry.reviewer],
                ['Environment', entry.name || 'Isolated drill'],
                ['Status', <Status value={entry.status} />],
                ['Started', time(entry.timestamp)],
                ['Finished', entry.finished && time(entry.finished)],
                ...(entry.target
                  ? [
                      ['Version', entry.target.version],
                      ['Replicas', entry.target.replicas],
                    ]
                  : []),
              ]}
            />
            <p>{entry.detail || 'Waiting for verification.'}</p>
          </>
        )}
        {kind === 'report' && (
          <>
            <p>{report.namespace}</p>
            <Details
              rows={[
                ['Started', time(Date.parse(report.started) / 1000)],
                ['Requests', report.requests],
                ['Errors', report.errors],
                ['Success', report.success_percent != null ? report.success_percent + '%' : '—'],
                ['p95 (ms)', report.p95_ms],
                ['Recovery (s)', report.recovery_seconds],
                ['Replacement quotes', report.replacement_quotes],
                ['Cleanup', report.cleanup ? 'Confirmed' : 'Check namespace'],
              ]}
            />
            {report.timeline?.map((e) => (
              <p className="timeline" key={e.event}>
                <b>+{e.seconds}s</b> {e.event}
              </p>
            ))}
          </>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {review && (
          <p className="explain">
            <ShieldCheck />
            This change goes to independent review. No resources change until approval.
          </p>
        )}
        {labels[kind] && (
          <div className="buttons">
            <button type="button" className="button" onClick={close}>
              Cancel
            </button>
            <button
              className={'button ' + (kind === 'delete' ? 'danger' : 'primary')}
              disabled={
                sending ||
                disabled ||
                (kind === 'update' &&
                  row.spec.version === version &&
                  row.spec.replicas === replicas)
              }
            >
              {review ? 'Request review' : labels[kind]}
            </button>
          </div>
        )}
      </form>
    </dialog>
  )
}

function App({ exit }) {
  const [tab, setTab] = useState('Reviews')
  const [data, setData] = useState(null)
  const [page, setPage] = useState('Overview')
  const [modal, open] = useState(null)
  const [issue, setIssue] = useState('')
  const [job, setJob] = useState(null)
  async function refresh() {
    try {
      setData(await api('platform'))
      setIssue('')
    } catch {
      setIssue('Portal disconnected. Retrying the local connection…')
    }
  }
  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 3000)
    return () => clearInterval(id)
  }, [])
  async function send(body) {
    const result = await api('actions', body)
    if (result.pending) {
      setPage('Security')
      setTab('Reviews')
    }
    setJob(result.id)
    await refresh()
  }
  const active = data?.activity?.find((e) => e.id === job || e.status === 'Running')
  const connected = data?.connected && !issue
  const disabled = !connected || data?.busy
  const overview = page === 'Overview'
  const role = data?.identity?.role
  const owner = role === 'owner'
  const canDeploy = (owner || role === 'developer') && data.projects.length > 0
  const go = (p) => {
    setPage(p)
    window.scrollTo(0, 0)
  }
  return (
    <>
      <header>
        <div className="wrap top">
          <button className="logo" onClick={() => go('Overview')} aria-label="CloudPilot home">
            <svg width="34" height="34" viewBox="0 0 36 36" fill="none" aria-hidden="true">
              <path d="M3 17L33 4 22 33l-5-12 10-11-13 9z" fill="#54e6c3" />
              <path d="M5 23l9-2-6 9z" fill="#2ca88c" />
            </svg>
            CloudPilot
          </button>
          <nav>
            {Object.entries(tabs)
              .filter(([label]) => owner || label !== 'Reliability')
              .map(([label, Icon]) => (
                <button
                  key={label}
                  onClick={() => go(label)}
                  aria-current={page === label ? 'page' : undefined}
                >
                  <Icon />
                  {label}
                </button>
              ))}
          </nav>
          <span className={'cluster ' + (connected ? '' : 'disconnected')}>
            <i />
            kind-cloudpilot
          </span>
          <a
            className="github"
            href={repo}
            title="Personal GitHub repository"
            aria-label="GitHub repository"
            target="_blank"
            rel="noreferrer"
          >
            <Github />
          </a>
          <button aria-label="Sign out" title="Sign out" onClick={exit}>
            <LogOut />
          </button>
        </div>
      </header>
      <main className="wrap">
        <div className="hero">
          <div>
            <div className="eyebrow">Developer platform</div>
            <h1>{overview ? 'Platform overview' : page}</h1>
          </div>
          <div className="actions">
            {owner && page !== 'Security' && (
              <button
                disabled={disabled}
                className="button"
                onClick={() => open({ kind: 'drill' })}
              >
                <FlaskConical />
                Run drill
              </button>
            )}
            {canDeploy && page !== 'Security' && (
              <button
                disabled={disabled}
                className="button primary"
                onClick={() => open({ kind: 'deploy' })}
              >
                <Plus />
                Deploy service
              </button>
            )}
            {data && (
              <span className="userBadge">
                <span>{data.identity.name}</span>
                <small>
                  {role} · {data.identity.team}
                </small>
              </span>
            )}
          </div>
        </div>
        {(issue || data?.warnings?.length > 0) && (
          <div className="notice amber">
            <CircleAlert />
            {issue || data.warnings.join(' ')}
          </div>
        )}
        {active && (
          <div
            role="status"
            className={'notice ' + (active.status === 'Failed' ? 'amber' : 'mint')}
          >
            {active.status === 'Running' ? <LoaderCircle className="spin" /> : <Rocket />}
            <span className="grow">
              {active.name ? active.name + ' · ' + active.action : 'Recovery drill'} ·{' '}
              {active.status} {active.detail}
            </span>
            {data.links?.[active.name] && (
              <a target="_blank" rel="noreferrer" href={data.links[active.name].url}>
                Open service <ExternalLink />
              </a>
            )}
            {!data.busy && (
              <button aria-label="Dismiss" onClick={() => setJob(null)}>
                <X />
              </button>
            )}
          </div>
        )}
        {!data?.updated ? (
          <div className="empty">
            <LoaderCircle className="spin" />
            Connecting to Kind…
          </div>
        ) : (
          <div className={overview ? 'grid' : 'stack'}>
            {overview && (
              <>
                <Traffic data={data} />
                <Health data={data} />
              </>
            )}
            {(overview || page === 'Environments') && (
              <Environments
                rows={data.environments}
                open={open}
                go={overview ? () => go('Environments') : null}
              />
            )}
            {(overview || page === 'Activity') && (
              <ActivityLog
                entries={data.activity}
                open={open}
                go={overview ? () => go('Activity') : null}
              />
            )}
            {page === 'Security' && <Security {...{ data, refresh, tab, setTab }} run={setJob} />}
            {owner && page === 'Reliability' && <Reliability data={data} open={open} />}
          </div>
        )}
        <footer>
          <span>
            <ShieldCheck />
            Local Kind · AWS mocked
          </span>
          <span>
            {data?.updated
              ? 'Updated ' + new Date(data.updated * 1000).toLocaleTimeString('en-GB')
              : ''}
          </span>
        </footer>
      </main>
      {modal && (
        <Dialog
          key={modal.kind}
          links={data.links}
          data={data}
          {...{ modal, open, send, disabled }}
          close={() => open(null)}
        />
      )}
    </>
  )
}

function Shell() {
  const [signed, setSigned] = useState(!!sessionStorage.getItem('cp-session'))
  useEffect(() => {
    const clear = () => setSigned(false)
    window.addEventListener('cp-signout', clear)
    return () => window.removeEventListener('cp-signout', clear)
  }, [])
  async function exit() {
    try {
      await api('logout', {})
    } finally {
      sessionStorage.removeItem('cp-session')
      setSigned(false)
    }
  }
  return signed ? <App exit={exit} /> : <SignIn onLogin={() => setSigned(true)} />
}
createRoot(document.getElementById('root')).render(<Shell />)
