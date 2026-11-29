import { useEffect, useRef, useState } from 'react';
import researchApi from '../../services/research';

/**
 * Poll a background job until it finishes.
 * Returns the latest job record with its accumulated log lines, or null when no job is set.
 * `onDone(job)` fires once when the job completes or fails.
 */
export function useJob(jobId, onDone) {
  const [job, setJob] = useState(null);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  useEffect(() => {
    if (!jobId) {
      setJob(null);
      return undefined;
    }
    let cancelled = false;
    let timer = null;
    let logs = [];
    let failures = 0;

    const tick = async () => {
      try {
        const update = await researchApi.job(jobId, logs.length);
        if (cancelled) return;
        failures = 0;
        logs = logs.concat(update.logs || []);
        const merged = { ...update, logs };
        setJob(merged);
        if (update.status === 'completed' || update.status === 'failed') {
          if (doneRef.current) doneRef.current(merged);
          return;
        }
      } catch (error) {
        if (cancelled) return;
        failures += 1;
        if (error.status === 404 || failures >= 5) {
          const lost = {
            id: jobId,
            status: 'failed',
            progress: 0,
            logs,
            error: error.status === 404 ? 'The server no longer knows this job (was it restarted?)' : error.message,
          };
          setJob(lost);
          if (doneRef.current) doneRef.current(lost);
          return;
        }
      }
      timer = setTimeout(tick, 1000);
    };

    tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [jobId]);

  return job;
}

/** Id of a job of this kind that is still queued or running, so a page reload can pick it up again. */
export async function findActiveJob(kind) {
  try {
    const data = await researchApi.jobs(kind);
    const active = (data.jobs || []).find((j) => j.status === 'queued' || j.status === 'running');
    return active ? active.id : null;
  } catch (error) {
    return null;
  }
}

export default useJob;
