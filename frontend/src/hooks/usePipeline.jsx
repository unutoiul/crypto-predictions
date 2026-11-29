import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import api from '../services/api';

const PipelineContext = createContext(null);
const STORE_KEY = 'cc.pipeline';
const EMPTY = { analysis: '', training: '', strategy: '' };

function remembered() {
  try {
    return JSON.parse(window.localStorage.getItem(STORE_KEY)) || {};
  } catch (e) {
    return {};
  }
}

/**
 * The saved studies, trainings and strategies, and the one of each that is being looked at.
 * The four step tabs share it, so what is picked in one step is what the next step starts from.
 * The choice survives a reload of the page.
 */
export function PipelineProvider({ children }) {
  const [options, setOptions] = useState(null);
  const [lists, setLists] = useState({ analysis: null, training: null, strategy: null });   // null: not read yet
  const [selected, setSelected] = useState(() => ({ ...EMPTY, ...(remembered().selected || {}) }));
  const [chosen, setChosen] = useState(() => remembered().chosen || {});    // training id -> pattern ids for the backtest
  const [error, setError] = useState('');
  const started = useRef({});
  const documents = useRef(new Map());

  useEffect(() => {
    try {
      window.localStorage.setItem(STORE_KEY, JSON.stringify({ selected, chosen }));
    } catch (e) {
      // storage is blocked: the choice lasts until the page is reloaded
    }
  }, [selected, chosen]);

  /** Read a list again; `selectId` opens that document (one that has just been made, for instance). */
  const reload = useCallback(async (kind, selectId) => {
    try {
      const items = await api.pipelineList(kind);
      setLists((current) => ({ ...current, [kind]: items }));
      setSelected((current) => {
        const known = items.some((item) => item.id === current[kind]);
        const next = selectId || (known ? current[kind] : (items[0]?.id || ''));
        return next === current[kind] ? current : { ...current, [kind]: next };
      });
      setError('');
    } catch (e) {
      setLists((current) => ({ ...current, [kind]: current[kind] || [] }));
      setError(e.message);
    }
  }, []);

  /** Lists and options are fetched the first time a tab needs them, not when the app starts. */
  const ensure = useCallback((kinds) => {
    if (!started.current.options) {
      started.current.options = true;
      api.pipelineOptions().then(setOptions).catch((e) => {
        started.current.options = false;
        setError(e.message);
      });
    }
    kinds.forEach((kind) => {
      if (!started.current[kind]) {
        started.current[kind] = true;
        reload(kind);
      }
    });
  }, [reload]);

  const select = useCallback((kind, id) => setSelected((current) => ({ ...current, [kind]: id })), []);

  const remove = useCallback(async (kind, id) => {
    await api.pipelineDelete(kind, id);
    documents.current.delete(id);
    await reload(kind);
  }, [reload]);

  /** A saved document by id; read once, then kept (documents never change after they are saved). */
  const fetchDocument = useCallback(async (kind, id) => {
    if (!documents.current.has(id)) documents.current.set(id, await api.pipelineGet(kind, id));
    return documents.current.get(id);
  }, []);

  const choose = useCallback((trainingId, ids) => setChosen((current) => ({ ...current, [trainingId]: ids })), []);

  const value = useMemo(() => ({
    options, lists, selected, chosen, error, reload, ensure, select, remove, fetchDocument, choose,
    refreshOptions: () => api.pipelineOptions().then(setOptions).catch((e) => setError(e.message)),
    clearError: () => setError(''),
  }), [options, lists, selected, chosen, error, reload, ensure, select, remove, fetchDocument, choose]);

  return <PipelineContext.Provider value={value}>{children}</PipelineContext.Provider>;
}

/** The pipeline state; `kinds` are the lists this view needs ('analysis', 'training', 'strategy'). */
export function usePipeline(...kinds) {
  const context = useContext(PipelineContext);
  const { ensure } = context;
  const wanted = kinds.join(',');
  useEffect(() => {
    ensure(wanted ? wanted.split(',') : []);
  }, [ensure, wanted]);
  return context;
}

/** One saved document: { document, loading, error }. */
export function usePipelineDocument(kind, id) {
  const { fetchDocument } = useContext(PipelineContext);
  const [state, setState] = useState({ document: null, loading: false, error: '' });
  useEffect(() => {
    if (!id) {
      setState({ document: null, loading: false, error: '' });
      return undefined;
    }
    let cancelled = false;
    setState((current) => ({ document: current.document?.id === id ? current.document : null, loading: true, error: '' }));
    fetchDocument(kind, id)
      .then((document) => !cancelled && setState({ document, loading: false, error: '' }))
      .catch((e) => !cancelled && setState({ document: null, loading: false, error: e.message }));
    return () => {
      cancelled = true;
    };
  }, [kind, id, fetchDocument]);
  return state;
}

export default usePipeline;
