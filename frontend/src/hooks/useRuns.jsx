import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import api from '../services/api';

const RunsContext = createContext(null);

/**
 * The saved runs and the one being looked at. The Training and Backtest tabs share it, so a
 * run (and the regime inside it) picked in one tab is the one shown in the other.
 */
export function RunsProvider({ children }) {
  const [runs, setRuns] = useState([]);
  const [listed, setListed] = useState(false);
  const [runId, setRunId] = useState('');
  const [results, setResults] = useState(null);
  const [loadingRun, setLoadingRun] = useState(false);
  const [regime, setRegime] = useState('');
  const [error, setError] = useState('');
  const [stamp, setStamp] = useState(0);
  const started = useRef(false);

  /** Re-read the list; `selectId` opens that run (a run that has just finished, for instance). */
  const reload = useCallback(async (selectId) => {
    try {
      const data = await api.runs();
      const list = data.runs || [];
      setRuns(list);
      setRunId((current) => {
        if (selectId) return selectId;
        return list.some((run) => run.run_id === current) ? current : (list[0]?.run_id || '');
      });
      if (selectId) setStamp((n) => n + 1); // the same id can hold new results after a resume
      setError('');
    } catch (e) {
      setError(e.message);
    } finally {
      setListed(true);
    }
  }, []);

  /** The list is fetched the first time a tab needs it, not when the app starts. */
  const ensureLoaded = useCallback(() => {
    if (!started.current) {
      started.current = true;
      reload();
    }
  }, [reload]);

  useEffect(() => {
    if (!runId) {
      setResults(null);
      return undefined;
    }
    let cancelled = false;
    setLoadingRun(true);
    api
      .run(runId)
      .then((data) => !cancelled && setResults(data))
      .catch((e) => !cancelled && setError(e.message))
      .finally(() => !cancelled && setLoadingRun(false));
    return () => {
      cancelled = true;
    };
  }, [runId, stamp]);

  const remove = useCallback(async (id) => {
    await api.deleteRun(id);
    await reload();
  }, [reload]);

  const value = useMemo(() => {
    const current = results && results.run_id === runId ? results : null;
    const regimeNames = Object.keys(current?.regimes || {});
    return {
      runs, listed, runId, results: current, loadingRun, error, regimeNames,
      regime: regimeNames.includes(regime) ? regime : (regimeNames[0] || ''),
      select: setRunId, selectRegime: setRegime, reload, remove, ensureLoaded, clearError: () => setError(''),
    };
  }, [runs, listed, runId, results, loadingRun, error, regime, reload, remove, ensureLoaded]);

  return <RunsContext.Provider value={value}>{children}</RunsContext.Provider>;
}

export function useRuns() {
  const context = useContext(RunsContext);
  const { ensureLoaded } = context;
  useEffect(() => {
    ensureLoaded();
  }, [ensureLoaded]);
  return context;
}

export default useRuns;
