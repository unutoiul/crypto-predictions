import { useCallback, useEffect, useState } from 'react';
import api from '../services/api';
import { useJob, findActiveJob } from './useJob';

const REFRESH_MS = 60000;

/**
 * The trade desk's three read-outs (forecasts, market backdrop, events) and its set-up job.
 * Forecasts load first: the other two need the hourly bars that the set-up downloads.
 */
export function useDesk(connected) {
  const [forecast, setForecast] = useState(null);
  const [backdrop, setBackdrop] = useState(null);
  const [events, setEvents] = useState(null);
  const [errors, setErrors] = useState({});
  const [jobId, setJobId] = useState(null);

  const fail = (key, error) => setErrors((current) => ({ ...current, [key]: error ? error.message : undefined }));

  const loadForecast = useCallback(async () => {
    try {
      const data = await api.deskForecast();
      setForecast(data);
      fail('forecast');
      return data.status === 'ready';
    } catch (error) {
      fail('forecast', error);
      return false;
    }
  }, []);

  const loadContext = useCallback(() => {
    api.deskBackdrop().then((data) => { setBackdrop(data); fail('backdrop'); }).catch((error) => fail('backdrop', error));
    api.deskEvents().then((data) => { setEvents(data); fail('events'); }).catch((error) => fail('events', error));
  }, []);

  const load = useCallback(async () => {
    if (await loadForecast()) loadContext();
  }, [loadForecast, loadContext]);

  useEffect(() => {
    if (!connected) return undefined;
    load();
    findActiveJob('desk').then((id) => id && setJobId(id));
    const timer = setInterval(loadForecast, REFRESH_MS);
    return () => clearInterval(timer);
  }, [connected, load, loadForecast]);

  const job = useJob(jobId, (finished) => {
    if (finished.status === 'completed') load();
  });
  const busy = Boolean(job) && (job.status === 'queued' || job.status === 'running');

  const setUp = useCallback(async () => {
    try {
      const started = await api.startDeskTraining();
      setJobId(started.id);
      fail('train');
    } catch (error) {
      fail('train', error);
    }
  }, []);

  return { forecast, backdrop, events, errors, job, busy, setUp, reload: load };
}

export default useDesk;
