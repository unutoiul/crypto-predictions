import { useCallback, useEffect, useState } from 'react';
import api from '../services/api';
import { useJob } from './useJob';

const FRESH_MS = 60 * 60 * 1000;
const isActive = (job) => job.status === 'queued' || job.status === 'running';

/**
 * The whole-market lead-lag scan. Shows the server's last scan at once, and starts a new
 * one when there is none or it is more than an hour old.
 * Returns { result, running, progress, detail, error, start }.
 */
export function useMarketScan(onLog) {
  const [result, setResult] = useState(null);
  const [jobId, setJobId] = useState(null);
  const [error, setError] = useState('');

  const start = useCallback(async () => {
    setError('');
    try {
      const job = await api.startScan();
      setJobId(job.id);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { jobs = [] } = await api.jobs('scan');
        const running = jobs.find(isActive);
        const last = jobs.find((job) => job.status === 'completed');
        const saved = last ? (await api.job(last.id)).result : null;
        if (cancelled) return;
        if (saved) setResult(saved);
        if (running) setJobId(running.id);
        else if (!saved || Date.now() - saved.as_of_ms > FRESH_MS) start();
      } catch (e) {
        if (!cancelled) setError(e.message);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [start]);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed' && finished.result) {
      setResult(finished.result);
      onLog(`Lag measured for ${Object.keys(finished.result.results).length} coins`, 'success');
    } else {
      setError(finished.error || 'The lag scan failed.');
      onLog(`Lag scan failed: ${finished.error}`, 'error');
    }
  });
  const running = Boolean(job && isActive(job));

  return { result, running, progress: job?.progress || 0, detail: job?.detail || '', error, start };
}

export default useMarketScan;
