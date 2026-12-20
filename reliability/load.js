import http from 'k6/http';
import { check } from 'k6';
import exec from 'k6/execution';

export const options = {
  scenarios: {
    quotes: {
      executor: 'constant-arrival-rate', rate: 20, timeUnit: '1s',
      duration: '60s', preAllocatedVUs: 10, maxVUs: 20, gracefulStop: '4s',
    },
  },
  noConnectionReuse: true,
  maxRedirects: 0,
  thresholds: {
    dropped_iterations: ['count==0'],
    checks: ['rate>=0.995'],
    http_req_duration: ['p(95)<250'],
    http_reqs: ['count>=1200'],
  },
};

export default function () {
  const res = http.post('http://checkout:80/checkout',
    JSON.stringify({ sku: 'notebook', quantity: 2 }),
    { headers: { 'Content-Type': 'application/json' }, timeout: '2s' });
  let body;
  try { body = res.json(); } catch { body = null; }
  const ok = check(res, {
    'correct quote': r => r.status === 200 && !!body && body.sku === 'notebook'
      && body.quantity === 2 && body.total_paise === 25000 && body.currency === 'INR'
      && typeof body.pod === 'string' && body.pod.startsWith('checkout-'),
  });
  // One bounded sample per request. Never log the raw request or response.
  console.log('QUOTE ' + JSON.stringify({
    ms: res.timings.duration, at: exec.instance.currentTestRunDuration,
    ok, pod: ok ? body.pod : null,
  }));
}
