import React, { useState, useEffect } from 'react'
import {
  KeyRound,
  Users,
  ShieldCheck,
  ClipboardCheck,
  History,
  Folder,
  Copy,
  ArrowRight,
  Eye,
  X,
  Plus,
  LockKeyhole,
  UserPlus,
  Check,
  Trash2,
  RefreshCw,
} from 'lucide-react'
import { time } from './overview'
import './security.css'

const setupCommand = String.raw`.\.venv\Scripts\python.exe -m portal.owner`
export async function api(endpoint, body) {
  const token = sessionStorage.getItem('cp-session')
  const response = await fetch('/api/' + endpoint, {
    method: body ? 'POST' : 'GET',
    headers: {
      'Content-Type': 'application/json',
      'X-CloudPilot': 'portal',
      ...(token ? { Authorization: 'Bearer ' + token } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  const result = await response.json()
  if (!response.ok) {
    if (
      response.status === 401 &&
      endpoint !== 'login' &&
      endpoint !== 'vault' &&
      sessionStorage.getItem('cp-session') === token
    ) {
      sessionStorage.removeItem('cp-session')
      window.dispatchEvent(new Event('cp-signout'))
    }
    throw new Error(result.detail || 'The portal could not complete the request.')
  }
  return result
}

export function SignIn({ onLogin }) {
  const [configured, setConfigured] = useState(null)
  const [join, setJoin] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    const check = () =>
      api('setup')
        .then((x) => {
          setConfigured(x.configured)
          setError('')
        })
        .catch(() => setError('Unable to reach the local portal.'))
    check()
    const id = setInterval(() => {
      if (!configured) check()
    }, 4000)
    return () => clearInterval(id)
  }, [configured])
  async function submit(e) {
    e.preventDefault()
    const form = e.currentTarget
    const fields = Object.fromEntries(new FormData(form))
    setBusy(true)
    try {
      const result = await api('login', fields)
      form.reset()
      sessionStorage.setItem('cp-session', result.token)
      onLogin()
    } catch (exc) {
      setError(exc.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <main className="auth">
      <section className="gate">
        <div className="authBrand">
          <svg width="36" height="36" viewBox="0 0 36 36">
            <path d="M3 17L33 4 22 33l-5-12 10-11-13 9z" fill="#54e6c3" />
            <path d="M5 23l9-2-6 9z" fill="#2ca88c" />
          </svg>
          CloudPilot
        </div>
        <div className="panel">
          <div className="gateHead">
            <span className="tile mint">
              <LockKeyhole />
            </span>
            <h1>
              {configured === null
                ? 'Connecting…'
                : !configured
                  ? 'Set up your workspace'
                  : join
                    ? 'Activate your account'
                    : 'Welcome back'}
            </h1>
            <p>
              {configured === false
                ? 'Create the owner account from a private PowerShell terminal in the CloudPilot project folder.'
                : join
                  ? 'Use the invitation from your workspace owner.'
                  : 'Sign in to the developer platform.'}
            </p>
          </div>
          {configured === false && (
            <div className="setup">
              <div className="cmd">
                <code>{setupCommand}</code>
                <button
                  aria-label="Copy setup command"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(setupCommand)
                      setCopied(true)
                    } catch {
                      setError('Select and copy the command above.')
                    }
                  }}
                >
                  {copied ? <Check /> : <Copy />}
                </button>
              </div>
              <ol>
                <li>Run the command and enter a private passphrase of at least 15 characters.</li>
                <li>
                  This page will refresh automatically. Sign in as <b>owner</b>.
                </li>
              </ol>
              <div className="waiting">
                <RefreshCw />
                Waiting for local setup
              </div>
            </div>
          )}
          {configured && (
            <form onSubmit={submit} key={String(join)}>
              <label>
                Username
                <input
                  name="name"
                  required
                  autoComplete="username"
                  placeholder="Username"
                  defaultValue={join ? '' : 'owner'}
                />
              </label>
              {join && (
                <label>
                  Invitation code
                  <input name="code" type="password" autoComplete="off" required />
                </label>
              )}
              <label>
                {join ? 'Choose a passphrase' : 'Passphrase'}
                <input
                  name="password"
                  type="password"
                  minLength={join ? 15 : 1}
                  maxLength={128}
                  autoComplete={join ? 'new-password' : 'current-password'}
                  required
                  placeholder={join ? '15–128 characters' : 'Enter your passphrase'}
                />
              </label>
              <button disabled={busy} className="button primary">
                {join ? 'Activate and sign in' : 'Sign in'}
                <ArrowRight />
              </button>
              <button
                className="link"
                type="button"
                onClick={() => {
                  setError('')
                  setJoin(!join)
                }}
              >
                {join ? 'Back to sign in' : 'Activate an invitation'}
              </button>
            </form>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </div>
        <div className="authFoot">
          <ShieldCheck />
          Local workspace <span>·</span> kind-cloudpilot
        </div>
      </section>
    </main>
  )
}

const modes = {
  teams: 'Create team',
  projects: 'Create project',
  invite: 'Invite member',
  disable: 'Disable account',
  store: 'Store or rotate secret',
  reveal: 'Reveal secret',
  delete: 'Delete secret',
}
function AdminForm({ mode, record, data, close, submit }) {
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const vault = ['store', 'reveal', 'delete'].includes(mode)
  const destructive = ['delete', 'disable'].includes(mode)
  const dialog = React.useRef(null)
  useEffect(() => {
    dialog.current.showModal()
    return () => dialog.current?.close()
  }, [])
  useEffect(() => {
    if (result) {
      const id = setTimeout(close, 30000)
      return () => clearTimeout(id)
    }
  }, [result])
  async function save(e) {
    e.preventDefault()
    const form = e.currentTarget
    const fields = Object.fromEntries(new FormData(form))
    if (mode === 'projects') {
      fields.cap = Number(fields.cap)
      fields.protected = !!fields.protected
    }
    if (vault) fields.action = mode
    setBusy(true)
    try {
      const response = await submit(vault ? 'vault' : mode, fields)
      form.reset()
      if (response.code || response.value) setResult(response)
      else close()
    } catch (exc) {
      setError(exc.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <dialog ref={dialog} onCancel={close} aria-label={modes[mode]}>
      <form onSubmit={save}>
        <div className="split">
          <h2>{modes[mode]}</h2>
          <button type="button" aria-label="Close" onClick={close}>
            <X />
          </button>
        </div>
        {result ? (
          <>
            <p>
              {result.code
                ? 'Share this one-use code privately. It expires in 15 minutes.'
                : 'Secret value'}
            </p>
            <pre className="private">{result.code || result.value}</pre>
            <p className="hint">This view closes in 30 seconds.</p>
          </>
        ) : (
          <>
            {record ? (
              <>
                <p>
                  <b>
                    {record.project && record.project + ' / '}
                    {record.name}
                  </b>
                </p>
                <input type="hidden" name="name" value={record.name} />
                {vault && <input type="hidden" name="project" value={record.project} />}
              </>
            ) : (
              <label>
                {mode === 'invite' ? 'Username' : vault ? 'Secret name' : 'Name'}
                <input
                  name="name"
                  autoComplete="off"
                  required
                  pattern={vault ? '[A-Z][A-Z0-9_]{1,47}' : '[a-z][a-z0-9\\-]{1,23}'}
                  placeholder={vault ? 'SERVICE_TOKEN' : 'e.g. payments'}
                />
              </label>
            )}
            {['projects', 'invite'].includes(mode) && (
              <label>
                Team
                <select name="team">
                  {data.teams.map((t) => (
                    <option key={t.name}>{t.name}</option>
                  ))}
                </select>
              </label>
            )}
            {mode === 'projects' && (
              <>
                <label>
                  Replica limit per deployment
                  <select name="cap" defaultValue="2">
                    <option>1</option>
                    <option>2</option>
                    <option>3</option>
                  </select>
                </label>
                <label className="checkline">
                  <input type="checkbox" name="protected" defaultChecked />
                  Require independent review for owner changes
                </label>
                <p className="hint">Developer changes always require approval.</p>
              </>
            )}
            {mode === 'invite' && (
              <>
                <label>
                  Role
                  <select name="role">
                    <option>viewer</option>
                    <option>developer</option>
                    <option>reviewer</option>
                  </select>
                </label>
                <p className="hint">
                  Viewers can inspect. Developers can request changes. Reviewers can approve or
                  reject them. Reissuing an invitation invalidates its old code.
                </p>
              </>
            )}
            {mode === 'disable' && (
              <p>
                This revokes the account, sessions and pending requests. To restore access, issue a
                new invitation.
              </p>
            )}
            {mode === 'store' && (
              <>
                {!record && (
                  <label>
                    Project
                    <select name="project">
                      {data.projects.map((p) => (
                        <option key={p.name}>{p.name}</option>
                      ))}
                    </select>
                  </label>
                )}
                <label>
                  Secret value
                  <input
                    type="password"
                    name="value"
                    required
                    maxLength="4096"
                    autoComplete="new-password"
                  />
                </label>
                <p className="hint">
                  Storing an existing name replaces the previous value. Use local lab values only.
                </p>
              </>
            )}
            {mode === 'reveal' && (
              <label>
                Confirm your owner passphrase
                <input type="password" name="password" required autoComplete="current-password" />
              </label>
            )}
            {mode === 'delete' && <p>This permanently removes the encrypted value.</p>}
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <div className="buttons">
              <button type="button" onClick={close}>
                Cancel
              </button>
              <button disabled={busy} className={'button ' + (destructive ? 'danger' : 'primary')}>
                {modes[mode]}
              </button>
            </div>
          </>
        )}
      </form>
    </dialog>
  )
}

export function Security({ data, refresh, tab, setTab, run }) {
  const [modal, setModal] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const me = data.identity
  const owner = me.role === 'owner'
  const pages = owner
    ? { Reviews: ClipboardCheck, Directory: Users, Vault: KeyRound, Audit: History }
    : { Reviews: ClipboardCheck }
  const open = (mode, record) => setModal({ mode, record })
  async function submit(path, body) {
    const result = await api(path, body)
    await refresh()
    return result
  }
  async function decide(item, approve) {
    setBusy(true)
    setError('')
    try {
      const result = await submit('review', { id: item.id, approve })
      if (result.id) run(result.id)
    } catch (exc) {
      setError(exc.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="stack security">
      <div className="secnav">
        {Object.entries(pages).map(([name, Icon]) => (
          <button
            key={name}
            aria-pressed={name === tab}
            onClick={() => {
              setError('')
              setTab(name)
            }}
          >
            <Icon />
            {name}
            {name === 'Reviews' ? ' (' + data.approvals.length + ')' : ''}
          </button>
        ))}
      </div>
      {error && <div className="notice amber">{error}</div>}
      {tab === 'Reviews' && (
        <>
          <section className="panel list">
            <div className="title">
              <h2>
                <ClipboardCheck />
                Pending changes
              </h2>
              <p>Requests expire in 30 minutes. A different reviewer must authorize each change.</p>
            </div>
            {data.approvals.map((item) => {
              const cmd = item.command
              const target =
                cmd.action === 'rollback'
                  ? data.environments.find((e) => e.name === cmd.name)?.previous
                  : cmd.spec
              return (
                <div className="event" key={item.id}>
                  <span className="grow">
                    <strong>
                      {cmd.action} · {cmd.name}{' '}
                      {target && ' · ' + target.version + ' × ' + target.replicas}
                    </strong>
                    <small>
                      {item.project} · requested by {item.actor} · {time(item.created)}
                    </small>
                  </span>
                  {me.name !== item.actor && ['reviewer', 'owner'].includes(me.role) ? (
                    <>
                      <button
                        className="dangerText"
                        disabled={busy}
                        onClick={() => decide(item, false)}
                      >
                        Reject
                      </button>
                      <button
                        className="button primary"
                        disabled={busy || data.busy || !data.connected}
                        onClick={() => decide(item, true)}
                      >
                        Approve
                      </button>
                    </>
                  ) : (
                    <span className="pill amber">Pending</span>
                  )}
                </div>
              )
            })}
            {!data.approvals.length && <div className="empty">No changes awaiting review.</div>}
          </section>
          <section className="panel list">
            <div className="title split">
              <h2>
                <Folder />
                Projects
              </h2>
              {owner && (
                <button className="button" onClick={() => open('projects')}>
                  <Plus />
                  Create project
                </button>
              )}
            </div>
            {data.projects.map((p) => (
              <div key={p.name} className="event">
                <span className="tile blue">
                  <Folder />
                </span>
                <span className="grow">
                  <strong>{p.name}</strong>
                  <small>
                    {p.team} · up to {p.cap} replicas
                  </small>
                </span>
                <span className={'pill ' + (p.protected ? 'purple' : 'mint')}>
                  {p.protected ? 'Protected' : 'Standard'}
                </span>
              </div>
            ))}
          </section>
        </>
      )}
      {owner && tab === 'Directory' && (
        <>
          <section className="panel list">
            <div className="title split">
              <h2>
                <Users />
                Teams
              </h2>
              <button className="button" onClick={() => open('teams')}>
                <Plus />
                Create team
              </button>
            </div>
            {data.teams.map((t) => (
              <div key={t.name} className="event">
                <span className="grow">
                  <strong>{t.name}</strong>
                  <small>
                    {data.projects
                      .filter((p) => p.team === t.name)
                      .map((p) => p.name)
                      .join(', ') || 'No projects'}
                  </small>
                </span>
              </div>
            ))}
          </section>
          <section className="panel list">
            <div className="title split">
              <h2>
                <Users />
                Accounts
              </h2>
              <button className="button primary" onClick={() => open('invite')}>
                <UserPlus />
                Invite member
              </button>
            </div>
            {data.users.map((u) => (
              <div key={u.name} className="event">
                <span className="grow">
                  <strong>{u.name}</strong>
                  <small>
                    {u.team} · {u.role}
                  </small>
                </span>
                <span className="pill blue">
                  {!u.enabled
                    ? 'Disabled'
                    : u.active
                      ? 'Active'
                      : u.expires * 1000 < Date.now()
                        ? 'Expired'
                        : 'Invited'}
                </span>
                {!!u.enabled && u.name !== 'owner' && (
                  <button className="dangerText" onClick={() => open('disable', u)}>
                    Disable
                  </button>
                )}
              </div>
            ))}
          </section>
        </>
      )}
      {owner && tab === 'Vault' && (
        <section className="panel list">
          <div className="title split">
            <h2>
              <KeyRound />
              Local vault
            </h2>
            <button className="button primary" onClick={() => open('store')}>
              <Plus />
              Store secret
            </button>
          </div>
          {data.vault.map((v) => (
            <div className="event" key={v.project + '/' + v.name}>
              <span className="grow">
                <strong>{v.name}</strong>
                <small>
                  {v.project} · v{v.version} · {time(v.updated)}
                </small>
              </span>
              <button aria-label={'Reveal ' + v.name} onClick={() => open('reveal', v)}>
                <Eye />
              </button>
              <button aria-label={'Rotate ' + v.name} onClick={() => open('store', v)}>
                <RefreshCw />
              </button>
              <button aria-label={'Delete ' + v.name} onClick={() => open('delete', v)}>
                <Trash2 />
              </button>
            </div>
          ))}
          {!data.vault.length && <div className="empty">No secrets stored.</div>}
          <div className="note">
            Encrypted on this device. Revealing a value requires your owner passphrase.
          </div>
        </section>
      )}
      {owner && tab === 'Audit' && (
        <section className="panel list">
          <div className="title">
            <h2>
              <History />
              Audit log
            </h2>
            <p>Latest 150 security and deployment events</p>
          </div>
          {data.audit.map((a) => (
            <div className="event" key={a.id}>
              <span className="grow">
                <strong>
                  {a.event} {a.target && ' · ' + a.target}
                </strong>
                <small>
                  {time(a.timestamp)} · {a.actor} {a.project && ' · ' + a.project}
                </small>
              </span>
              <span
                className={
                  'pill ' + (['denied', 'blocked', 'Failed'].includes(a.outcome) ? 'amber' : 'mint')
                }
              >
                {a.outcome}
              </span>
            </div>
          ))}
        </section>
      )}
      {modal && <AdminForm {...modal} close={() => setModal(null)} data={data} submit={submit} />}
    </div>
  )
}
