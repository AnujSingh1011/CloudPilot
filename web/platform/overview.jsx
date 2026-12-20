import React, { useState } from 'react'
import {
  Activity,
  ArrowUpRight,
  Box,
  Boxes,
  ChevronRight,
  CircleCheck,
  CircleDot,
  Clock3,
  ExternalLink,
  FlaskConical,
  GitBranch,
  HeartPulse,
  Layers,
  LockKeyhole,
  Rocket,
  RotateCcw,
  Trash2,
  TriangleAlert,
} from 'lucide-react'

export const grafana = 'http://127.0.0.1:3300/d/cloudpilot-checkout'
export const money = (amount) => (amount == null ? '—' : '$' + amount.toFixed(5))
export const appName = (version) => (version === 'local' ? 'Release Lab' : 'Checkout API')
export const time = (t) =>
  new Date(t * 1000).toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
export const elapsed = (t) => {
  const seconds = Math.max(0, Math.floor(Date.now() / 1000 - t))
  if (seconds < 60) return 'Just now'
  if (seconds < 3600) return Math.floor(seconds / 60) + 'm ago'
  if (seconds < 86400) return Math.floor(seconds / 3600) + 'h ago'
  return Math.floor(seconds / 86400) + 'd ago'
}
export const actions = {
  deploy: 'Deployed',
  update: 'Updated',
  rollback: 'Rolled back',
  delete: 'Deleted',
  drill: 'Recovery drill',
  connect: 'Connected',
  disconnect: 'Disconnected',
}
const symbols = {
  deploy: Rocket,
  update: GitBranch,
  rollback: RotateCcw,
  delete: Trash2,
  drill: FlaskConical,
  connect: ExternalLink,
  disconnect: ExternalLink,
}

export function Status({ value }) {
  const tone = ['Healthy', 'Succeeded', 'Passed', 'resolved'].includes(value)
    ? 'mint'
    : value === 'Running'
      ? 'blue'
      : 'amber'
  return (
    <span className={'pill ' + tone}>
      <i />
      {value}
    </span>
  )
}

const nowValue = (values, end) =>
  values?.length && end - values.at(-1)[0] < 25 ? values.at(-1)[1] : null
const axis = (t) =>
  new Date(t * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

export function Traffic({ data }) {
  const [range, setRange] = useState(15)
  const [hover, setHover] = useState(null)
  const end = Math.floor(data.updated),
    start = end - range * 60
  const points = (data.metrics?.requests_per_second || []).filter(([t]) => t >= start)
  const recent = nowValue(points, end)
  const values = points.map((p) => p[1])
  const min = Math.min(...values),
    max = Math.max(...values)
  const step = Math.max(0.05, Math.ceil((max - min) * 5) / 20)
  const low = Math.max(0, Math.floor(min / step) * step - step)
  const high = low + step * 6
  const x = (t) => (600 * (t - start)) / (end - start)
  const y = (v) => (138 * (high - v)) / (high - low)
  const segments = []
  points.forEach((p, i) => {
    if (!i || p[0] - points[i - 1][0] > 15) segments.push([])
    segments.at(-1).push(p)
  })
  const focus =
    hover == null
      ? null
      : points.find(([t]) => Math.abs(x(t) - hover) < Math.max(5, 310 / (range * 6)))
  const last = points.at(-1)
  return (
    <section className="panel traffic">
      <div className="split">
        <h2>
          <Activity />
          Checkout traffic
        </h2>
        <div className="period">
          {[5, 15, 30].map((n) => (
            <button key={n} aria-pressed={range === n} onClick={() => setRange(n)}>
              {n}m
            </button>
          ))}
        </div>
      </div>
      <div className="rate">
        {recent?.toFixed(2) ?? '—'} <small>req/s</small>
      </div>
      {points.length > 1 ? (
        <div className="plot">
          {[0, 1, 2, 3].map((i) => (
            <div key={i} className="gridline" style={{ top: (i * 100) / 3 + '%' }}>
              <span>{(high - i * 2 * step).toFixed(2)}</span>
            </div>
          ))}
          <svg
            viewBox="0 0 600 138"
            preserveAspectRatio="none"
            role="img"
            aria-label={'Checkout requests per second for the last ' + range + ' minutes'}
            onPointerLeave={() => setHover(null)}
            onPointerMove={(e) => {
              const box = e.currentTarget.getBoundingClientRect()
              setHover(((e.clientX - box.left) * 600) / box.width)
            }}
          >
            <defs>
              <linearGradient id="wash" x1="0" x2="0" y1="0" y2="1">
                <stop stopColor="#40debc" stopOpacity=".32" />
                <stop offset="1" stopColor="#40debc" stopOpacity=".015" />
              </linearGradient>
            </defs>
            {segments.map((group, i) => {
              const line = group.map(([t, v], k) => (k ? 'L' : 'M') + x(t) + ',' + y(v)).join(' ')
              return (
                <g key={i}>
                  <path d={line + ' V138 H' + x(group[0][0]) + ' Z'} fill="url(#wash)" />
                  <path
                    d={line}
                    fill="none"
                    stroke="var(--mint)"
                    strokeWidth="2"
                    vectorEffect="non-scaling-stroke"
                    strokeLinejoin="round"
                  />
                </g>
              )
            })}
          </svg>
          {last && (
            <b
              className="beacon"
              style={{ left: x(last[0]) / 6 + '%', top: y(last[1]) / 1.38 + '%' }}
            />
          )}
          {focus && (
            <div className="cursor" style={{ left: x(focus[0]) / 6 + '%' }}>
              <span style={hover > 315 ? { right: 8 } : { left: 8 }}>
                {axis(focus[0])} · {focus[1].toFixed(2)} req/s
              </span>
            </div>
          )}
          <div className="axis">
            {[0, 1, 2, 3, 4].map((n) => (
              <span key={n}>{axis(start + n * range * 15)}</span>
            ))}
          </div>
        </div>
      ) : (
        <div className="empty">Waiting for Grafana traffic samples</div>
      )}
    </section>
  )
}

export function Health({ data }) {
  const live = data.environments?.find((r) => r.protected)
  const budget = nowValue(data.metrics?.budget_remaining, data.updated)
  const errors = nowValue(data.metrics?.error_ratio_30m, data.updated)
  const ready = live?.ready,
    total = live?.spec.replicas
  const rows = [
    ['Ready replicas', ready != null ? ready + ' / ' + total : '—', ready / total, 'blue'],
    [
      'Quote success',
      errors == null ? '—' : ((1 - errors) * 100).toFixed(2) + '%',
      1 - (errors ?? 1),
      'mint',
    ],
    ['Error budget left', budget == null ? '—' : (100 * budget).toFixed(1) + '%', budget, 'purple'],
  ]
  return (
    <section className="panel health">
      <div className="split">
        <h2>
          <HeartPulse />
          Service health
        </h2>
        <a href={grafana} target="_blank" rel="noreferrer">
          Grafana <ExternalLink />
        </a>
      </div>
      {rows.map(([label, value, fraction, tone], i) => (
        <div key={label} className="meter">
          <div className="split">
            <span>{label}</span>
            <strong>{value}</strong>
          </div>
          <div className={'bar ' + (fraction < 0.5 ? 'amber' : tone)}>
            <b style={{ width: Math.max(0, Math.min(100, (fraction || 0) * 100)) + '%' }} />
            {i === 0 &&
              total > 0 &&
              Array.from({ length: total - 1 }, (_, j) => (
                <i key={j} style={{ left: ((j + 1) * 100) / total + '%' }} />
              ))}
          </div>
        </div>
      ))}
      <div className="target">
        <CircleDot /> 99.5% success target <span>·</span> 30m window
      </div>
    </section>
  )
}

export function Environments({ rows, open, go }) {
  return (
    <section className="panel list env">
      <div className="split title">
        <h2>
          <Boxes />
          Environments <small>{rows.length}</small>
        </h2>
        {go && (
          <button className="link" onClick={go}>
            View all <ChevronRight />
          </button>
        )}
      </div>
      <div className="columns headings">
        <span>Environment</span>
        <span>Status</span>
        <span>Ready</span>
        <span>Cost · 1h</span>
        <span />
      </div>
      {rows.map((row) => {
        const Icon = row.protected ? Layers : row.spec.version === 'local' ? FlaskConical : Box
        return (
          <button
            key={row.name}
            className="columns row"
            onClick={() => open({ kind: 'detail', row })}
          >
            <span className="identity">
              <span
                className={
                  'tile ' +
                  (row.protected ? 'blue' : row.spec.version === 'local' ? 'amber' : 'purple')
                }
              >
                <Icon />
              </span>
              <span>
                <strong>
                  {row.name} {row.protected && <LockKeyhole size={12} />}
                </strong>
                <small>
                  {appName(row.spec.version)} · {row.spec.version}
                </small>
              </span>
            </span>
            <span>
              <Status value={row.status} />
            </span>
            <span className="numeric">
              {row.ready ?? '—'} / {row.spec.replicas}
            </span>
            <span className="numeric">{money(row.cost)}</span>
            <ChevronRight className="chev" />
          </button>
        )
      })}
      {!rows.length && <div className="empty">No environments reported.</div>}
      <div className="note">
        OpenCost · simulated USD {rows.some((r) => r.cost == null) && <span>— awaiting data</span>}
      </div>
    </section>
  )
}

export function ActivityLog({ entries, go, open }) {
  return (
    <section className="panel list history">
      <div className="split title">
        <h2>
          <Clock3 />
          {go ? 'Recent activity' : 'Activity log'}
        </h2>
        {go && (
          <button className="link" onClick={go}>
            View all <ChevronRight />
          </button>
        )}
      </div>
      {(go ? entries.slice(0, 4) : entries).map((entry) => {
        const Icon = symbols[entry.action]
        return (
          <button className="event" key={entry.id} onClick={() => open({ kind: 'event', entry })}>
            <span
              className={
                'tile ' +
                (entry.status === 'Succeeded'
                  ? 'mint'
                  : entry.status === 'Running'
                    ? 'blue'
                    : 'amber')
              }
            >
              <Icon />
            </span>
            <span className="grow">
              <strong>
                {entry.status === 'Succeeded' ? actions[entry.action] : entry.action} {entry.name}
              </strong>
              <small>
                {entry.target
                  ? appName(entry.target.version) + ' · ' + entry.target.version + ' · '
                  : ''}
                {entry.status}
              </small>
            </span>
            <time title={time(entry.timestamp)}>{elapsed(entry.timestamp)}</time>
          </button>
        )
      })}
      {!entries.length && <div className="empty">Your first portal action will appear here.</div>}
    </section>
  )
}

export function Reliability({ data, open }) {
  return (
    <>
      <section className="panel list">
        <div className="split title">
          <h2>
            <FlaskConical />
            Recovery reports
          </h2>
          <a href={grafana} target="_blank" rel="noreferrer">
            Grafana <ArrowUpRight />
          </a>
        </div>
        {data.reports?.map((r) => (
          <button
            key={r.namespace}
            className="event report"
            onClick={() => open({ kind: 'report', report: r })}
          >
            <span className={'tile ' + (r.passed ? 'mint' : 'amber')}>
              {r.passed ? <CircleCheck /> : <TriangleAlert />}
            </span>
            <span className="grow">
              <strong>{r.namespace}</strong>
              <small>{time(Date.parse(r.started) / 1000)}</small>
            </span>
            <span>
              {r.requests ?? '—'}
              <small>Quotes</small>
            </span>
            <span>
              {r.p95_ms ?? '—'} ms<small>p95</small>
            </span>
            <span>
              {r.recovery_seconds ?? '—'} s<small>Recovery</small>
            </span>
            <Status value={r.passed ? 'Passed' : 'Failed'} />
            <ChevronRight className="chev" />
          </button>
        ))}
        {!data.reports?.length && (
          <div className="empty">Run a drill to generate a recovery report.</div>
        )}
      </section>
      <section className="panel list">
        <div className="title">
          <h2>
            <Activity />
            Incident history
          </h2>
        </div>
        {data.incidents?.map((e, i) => (
          <div key={i} className="event">
            <span className="grow">
              <strong>{e.alert}</strong>
              <small>
                {time(e.timestamp)} · {e.severity}
              </small>
            </span>
            <Status value={e.status} />
          </div>
        ))}
        {!data.incidents?.length && (
          <div className="empty">No incident events available from the local receiver.</div>
        )}
      </section>
    </>
  )
}
