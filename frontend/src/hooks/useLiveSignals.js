import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../services/api';

const REFRESH_MS = 20000;

/**
 * The live read-out of one saved strategy, refreshed every twenty seconds while `strategyId` is set.
 * Returns { live, error, loading, refresh }. Bars only change when one closes, so most refreshes are cheap.
 */
export function useLiveSignals(strategyId, timeframes) {
  const [live, setLive] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const wanted = (timeframes || []).join(',');
  const latest = useRef(0);

  const refresh = useCallback(async () => {
    if (!strategyId) return;
    const ticket = ++latest.current;      // an older answer must not overwrite a newer request
    try {
      const data = await api.pipelineLive(strategyId, wanted ? wanted.split(',') : []);
      if (ticket !== latest.current) return;
      setLive(data);
      setError('');
    } catch (e) {
      if (ticket === latest.current) setError(e.message);
    } finally {
      if (ticket === latest.current) setLoading(false);
    }
  }, [strategyId, wanted]);

  useEffect(() => {
    if (!strategyId) {
      setLive(null);
      setError('');
      return undefined;
    }
    setLoading(true);
    refresh();
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [strategyId, refresh]);

  const current = live && live.strategy_id === strategyId ? live : null;
  return { live: current, error, loading: loading && !current, refresh };
}

export default useLiveSignals;
