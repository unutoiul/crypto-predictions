/**
 * Research engine API client (lead-lag analysis, training, backtests, live read-out).
 * Long operations are background jobs on the server: start one, then poll it.
 */
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

async function request(path, options) {
  const response = await fetch(`${API_BASE}${path}`, options);
  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status})`;
    try {
      const body = await response.json();
      if (body && body.detail) {
        detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail);
      }
    } catch (e) {
      // response had no JSON body; keep the generic message
    }
    const error = new Error(detail);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

const post = (path, body) =>
  request(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

export const researchApi = {
  baseUrl: API_BASE,
  health: () => request('/api/health'),
  config: () => request('/api/research/config'),
  regimes: () => request('/api/research/regimes'),
  inventory: () => request('/api/research/inventory'),
  startDownload: (body) => post('/api/research/download', body),
  importCsv: () => post('/api/research/import-csv'),
  startAnalysis: (body) => post('/api/research/analyze', body),
  stats: (name) => request(`/api/research/stats/${encodeURIComponent(name)}`),
  startBacktest: (body) => post('/api/research/backtest', body),
  jobs: (kind) => request(`/api/research/jobs${kind ? `?kind=${kind}` : ''}`),
  job: (id, logsAfter = 0) => request(`/api/research/jobs/${id}?logs_after=${logsAfter}`),
  runs: () => request('/api/research/runs'),
  run: (id) => request(`/api/research/runs/${encodeURIComponent(id)}`),
  deleteRun: (id) => request(`/api/research/runs/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  models: () => request('/api/research/models'),
  liveSignals: (runId, regime) => {
    const params = new URLSearchParams();
    if (runId) params.set('run_id', runId);
    if (regime) params.set('regime', regime);
    const query = params.toString();
    return request(`/api/research/signals/live${query ? `?${query}` : ''}`);
  },
  reportUrl: (id) => `${API_BASE}/api/research/runs/${encodeURIComponent(id)}/report`,
  fileUrl: (id, name) => `${API_BASE}/api/research/runs/${encodeURIComponent(id)}/files/${name}`,
};

export default researchApi;
