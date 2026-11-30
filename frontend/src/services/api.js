/**
 * The only place that talks to the backend.
 * Long operations are background jobs on the server: start one, then poll it.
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

export const api = {
  baseUrl: API_BASE,
  health: () => request('/api/health'),

  // Sign-in
  authStatus: () => request('/api/auth/status'),
  login: async (password) => {
    const data = await post('/api/auth/login', { password });
    setToken(data.token);
  },

  // Coin ranking, price-history downloads and background jobs
  marketUniverse: () => request('/api/market/universe'),
  startDownload: (body) => post('/api/data/download', body),
  jobs: (kind) => request(`/api/jobs${kind ? `?kind=${kind}` : ''}`),
  job: (id, logsAfter = 0) => request(`/api/jobs/${id}?logs_after=${logsAfter}`),

  // The pipeline: study -> training -> strategy -> live. `kind` is 'analysis', 'training' or 'strategy'.
  pipelineOptions: () => request('/api/pipeline/options'),
  pipelineCoverage: (coins, start, end, interval = '1m') => {
    const params = new URLSearchParams({ coins: coins.join(','), start, end, interval });
    return request(`/api/pipeline/coverage?${params}`);
  },
  pipelineImpacts: (coins, start, end, timeframes) => {
    const params = new URLSearchParams({ coins: coins.join(','), start, end, timeframes: timeframes.join(',') });
    return request(`/api/pipeline/impacts?${params}`);
  },
  pipelineDeleteStored: (symbols, interval = '1m') => post('/api/pipeline/stored/delete', { symbols, interval }),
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
};

export default api;
