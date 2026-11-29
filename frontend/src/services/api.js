/**
 * The only place that talks to the backend.
 * Long research operations are background jobs on the server: start one, then poll it.
 */
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

// Login token for a password-protected backend. Kept per browser; without storage it lasts until reload.
const TOKEN_KEY = 'cc.token';
let token = '';
try {
  token = window.localStorage.getItem(TOKEN_KEY) || '';
} catch (e) {
  // storage is blocked
}

function setToken(value) {
  token = value || '';
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch (e) {
    // storage is blocked
  }
}

/** Fired when the backend asks for a (new) sign-in. */
export const AUTH_REQUIRED_EVENT = 'cc:auth-required';

const authHeaders = (headers = {}) => (token ? { ...headers, Authorization: `Bearer ${token}` } : headers);

/** Links and EventSource cannot send headers, so the token goes in the query string. */
const withToken = (url) =>
  token ? `${url}${url.includes('?') ? '&' : '?'}access_token=${encodeURIComponent(token)}` : url;

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers: authHeaders(options.headers) });
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/api/auth/')) {
      setToken('');
      window.dispatchEvent(new Event(AUTH_REQUIRED_EVENT));
    }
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

const remove = (path) => request(path, { method: 'DELETE' });

const PIPELINE_PATH = { analysis: 'analyses', training: 'trainings', strategy: 'strategies' };

/** Download one pair to CSV, forwarding the server's progress lines to `onLog`. */
function downloadPair(symbol, { interval, startDate, endDate }, onLog) {
  const params = new URLSearchParams({ interval, start_date: startDate, end_date: endDate });
  return new Promise((resolve, reject) => {
    const source = new EventSource(withToken(`${API_BASE}/api/data/download/stream/${symbol}?${params}`));
    const parse = (event) => {
      try {
        return JSON.parse(event.data);
      } catch (e) {
        return null;
      }
    };
    const fail = (message) => {
      source.close();
      reject(new Error(message));
    };

    source.addEventListener('log', (event) => {
      const payload = parse(event);
      onLog(payload ? payload.message : event.data, payload ? payload.type : 'info');
    });
    source.addEventListener('done', (event) => {
      const payload = parse(event);
      if (!payload) {
        fail('Failed to parse completion response');
        return;
      }
      source.close();
      resolve(payload);
    });
    source.addEventListener('failed', (event) => fail(parse(event)?.message || 'Download failed'));
    source.onerror = () => fail('Connection lost while streaming download logs');
  });
}

export const api = {
  baseUrl: API_BASE,
  health: () => request('/api/health'),

  // Sign-in
  authStatus: () => request('/api/auth/status'),
  login: async (password) => {
    const data = await post('/api/auth/login', { password });
    setToken(data.token);
  },

  // Market data and CSV downloads
  marketUniverse: () => request('/api/market/universe'),
  startScan: () => post('/api/market/scan'),
  downloadPair,
  files: () => request('/api/data/list'),
  deleteFile: (filename) => remove(`/api/data/delete/${encodeURIComponent(filename)}`),
  correlations: (baseFile, altFiles) => {
    const params = new URLSearchParams({ base_file: baseFile, alt_files: altFiles.join(',') });
    return request(`/api/data/correlations?${params}`);
  },

  // Research engine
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
  deleteRun: (id) => remove(`/api/research/runs/${encodeURIComponent(id)}`),
  models: () => request('/api/research/models'),
  liveSignals: (runId, regime) => {
    const params = new URLSearchParams();
    if (runId) params.set('run_id', runId);
    if (regime) params.set('regime', regime);
    const query = params.toString();
    return request(`/api/research/signals/live${query ? `?${query}` : ''}`);
  },
  // The pipeline: study -> training -> strategy -> live. `kind` is 'analysis', 'training' or 'strategy'.
  pipelineOptions: () => request('/api/pipeline/options'),
  pipelineCoverage: (coins, start, end) => {
    const params = new URLSearchParams({ coins: coins.join(','), start, end });
    return request(`/api/pipeline/coverage?${params}`);
  },
  pipelineImpacts: (coins, start, end, timeframes) => {
    const params = new URLSearchParams({ coins: coins.join(','), start, end, timeframes: timeframes.join(',') });
    return request(`/api/pipeline/impacts?${params}`);
  },
  pipelineDeleteStored: (symbols) => post('/api/pipeline/stored/delete', { symbols }),
  pipelineListings: (coins) => request(`/api/pipeline/listings?${new URLSearchParams({ coins: coins.join(',') })}`),
  pipelineList: (kind) => request(`/api/pipeline/${PIPELINE_PATH[kind]}`).then((data) => data[PIPELINE_PATH[kind]] || []),
  pipelineGet: (kind, id) => request(`/api/pipeline/${PIPELINE_PATH[kind]}/${encodeURIComponent(id)}`),
  pipelineDelete: (kind, id) => remove(`/api/pipeline/${PIPELINE_PATH[kind]}/${encodeURIComponent(id)}`),
  pipelineStart: (kind, body) => post(`/api/pipeline/${PIPELINE_PATH[kind]}`, body),
  pipelineLive: (strategyId, timeframes) => {
    const params = new URLSearchParams({ strategy_id: strategyId });
    if (timeframes && timeframes.length) params.set('timeframes', timeframes.join(','));
    return request(`/api/pipeline/live?${params}`);
  },

  // Trade desk (Live Dashboard)
  deskForecast: () => request('/api/desk/forecast'),
  deskBackdrop: () => request('/api/desk/backdrop'),
  deskEvents: () => request('/api/desk/events'),
  startDeskTraining: () => post('/api/desk/train'),

  reportUrl: (id) => withToken(`${API_BASE}/api/research/runs/${encodeURIComponent(id)}/report`),
  fileUrl: (id, name) => withToken(`${API_BASE}/api/research/runs/${encodeURIComponent(id)}/files/${name}`),
};

export default api;
