import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';

const ActivityLogContext = createContext(null);
const MAX_ENTRIES = 2000;

/** The server stamps job lines with UTC clock time; show them in the same local time as everything else. */
function localTime(utcClock) {
  const [h, m, s] = (utcClock || '').split(':').map(Number);
  if (![h, m, s].every(Number.isFinite)) return utcClock || '';
  const now = new Date();
  const when = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), h, m, s));
  if (when - now > 12 * 3600 * 1000) when.setUTCDate(when.getUTCDate() - 1);   // written before midnight UTC
  return when.toLocaleTimeString();
}

/**
 * The one place where the app reports what it is doing: messages from the pages and every line
 * a background job writes (downloads, studies, training, backtests).
 */
export function ActivityLogProvider({ children }) {
  const [logs, setLogs] = useState([]);
  const [open, setOpen] = useState(false);
  const forwarded = useRef(new Map());   // job id -> how many of its lines are already in the log

  const addLog = useCallback((message, type = 'info', source = '') => {
    const timestamp = new Date().toLocaleTimeString();
    setLogs((current) => [...current, { timestamp, message, type, source }].slice(-MAX_ENTRIES));
  }, []);

  /** Append the lines of a job that are not in the log yet. A job shown in two places is logged once. */
  const addJobLines = useCallback((job) => {
    const lines = job?.logs || [];
    const done = forwarded.current.get(job.id) || 0;
    if (lines.length <= done) return;
    forwarded.current.set(job.id, lines.length);
    const fresh = lines.slice(done).map((line) => ({
      timestamp: localTime(line.time), message: line.message, source: job.title || '',
      type: /^failed|error|could not/i.test(line.message) ? 'error' : 'info',
    }));
    setLogs((current) => [...current, ...fresh].slice(-MAX_ENTRIES));
  }, []);

  const value = useMemo(() => ({
    logs, open, addLog, addJobLines,
    openLog: () => setOpen(true), closeLog: () => setOpen(false), clear: () => setLogs([]),
  }), [logs, open, addLog, addJobLines]);

  return <ActivityLogContext.Provider value={value}>{children}</ActivityLogContext.Provider>;
}

export function useActivityLog() {
  return useContext(ActivityLogContext);
}

export default useActivityLog;
