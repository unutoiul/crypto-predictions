import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import api from '../services/api';
import { JOB_KIND } from '../utils/pipeline';
import { useActivityLog } from './useActivityLog';
import { findActiveJob, useJob } from './useJob';

const PipelineContext = createContext(null);
const STORE_KEY = 'cc.pipeline';
const KINDS = ['analysis', 'training', 'strategy'];            // in the order the steps are made
const PARENT_KEY = { training: 'analysis_id', strategy: 'training_id' };
const NAMES = { analysis: 'Study', training: 'Training', strategy: 'Strategy' };
const EMPTY = { analysis: '', training: '', strategy: '' };

function remembered() {
  try {
    return JSON.parse(window.localStorage.getItem(STORE_KEY)) || {};
  } catch (e) {
    return {};
  }
}

/**
 * The study, training and strategy in view always belong together. Opening one of them moves the
 * others with it: the steps before it become the ones it was made from; the steps after it stay
 * when they were made from it, else become the newest one that was, else nothing.
 */
export function chainFor(lists, current, kind, id) {
  const find = (name, itemId) => (lists[name] || []).find((item) => item.id === itemId) || null;
  const next = { ...current, [kind]: id || '' };
  const at = KINDS.indexOf(kind);
  for (let i = at; i > 0; i -= 1) {
    const item = find(KINDS[i], next[KINDS[i]]);
    if (!item) break;
    next[KINDS[i - 1]] = item[PARENT_KEY[KINDS[i]]] || '';
  }
  for (let i = at + 1; i < KINDS.length; i += 1) {
    const name = KINDS[i];
    const parent = next[KINDS[i - 1]];
    const open = find(name, next[name]);
    if (!open || open[PARENT_KEY[name]] !== parent) {
      const newest = parent ? (lists[name] || []).find((item) => item[PARENT_KEY[name]] === parent) : null;
      next[name] = newest ? newest.id : '';
    }
  }
  return next;
}

/** What to open once the lists are known: the remembered chain if it still exists, else the latest finished work. */
function settle(lists, selected) {
  const anchor = KINDS.find((kind) => lists[kind].some((item) => item.id === selected[kind]));
  if (anchor) return chainFor(lists, selected, anchor, selected[anchor]);
  const latest = [...KINDS].reverse().find((kind) => lists[kind].length);
  return latest ? chainFor(lists, EMPTY, latest, lists[latest][0].id) : EMPTY;
}

const sameChain = (a, b) => KINDS.every((kind) => a[kind] === b[kind]);

/**
 * Everything the step tabs share: the saved studies, trainings and strategies, the chain of them
 * that is in view, and the background job of each step. It lives above the tabs, so a study that
 * finishes while another tab is open still appears in its list and becomes the one in view, and
 * what is opened in one step is what every other step shows. The choice survives a reload.
 */
export function PipelineProvider({ children }) {
  const { addLog } = useActivityLog();
  const [options, setOptions] = useState(null);
  const [lists, setLists] = useState({ analysis: null, training: null, strategy: null });   // null: not read yet
  const [selected, setSelected] = useState(() => ({ ...EMPTY, ...(remembered().selected || {}) }));
  const [chosen, setChosen] = useState(() => remembered().chosen || {});    // training id -> pattern ids for the backtest
  const [error, setError] = useState('');
  const [jobIds, setJobIds] = useState({ analysis: null, training: null, strategy: null });
  const [jobErrors, setJobErrors] = useState({});
  const known = useRef(lists);            // the lists as last read: a selection is checked against them at once
  const documents = useRef(new Map());
  const ready = KINDS.every((kind) => lists[kind]);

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
      known.current = { ...known.current, [kind]: items };
      setLists(known.current);
      if (selectId) setSelected((current) => chainFor(known.current, current, kind, selectId));
      setError('');
    } catch (e) {
      known.current = { ...known.current, [kind]: known.current[kind] || [] };
      setLists(known.current);
      setError(e.message);
    }
  }, []);

  const refreshOptions = useCallback(
    () => api.pipelineOptions().then(setOptions).catch((e) => setError(e.message)), []
  );

  useEffect(() => {
    refreshOptions();
    KINDS.forEach((kind) => {
      reload(kind);
      // a job that was started before the page was (re)loaded is picked up again
      findActiveJob(JOB_KIND[kind]).then((id) => id && setJobIds((current) => (current[kind] ? current : { ...current, [kind]: id })));
    });
  }, [reload, refreshOptions]);

  // once every list is known, and whenever one changes (a delete, a new document): keep one whole chain in view
  useEffect(() => {
    if (!ready) return;
    setSelected((current) => {
      const next = settle(lists, current);
      return sameChain(next, current) ? current : next;
    });
  }, [lists, ready]);

  const select = useCallback((kind, id) => setSelected((current) => {
    const next = KINDS.every((name) => known.current[name]) ? chainFor(known.current, current, kind, id) : { ...current, [kind]: id };
    return sameChain(next, current) ? current : next;
  }), []);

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

  // ---- the background job of each step
  const finished = (kind) => (job) => {
    if (job.status === 'completed' && job.result) {
      addLog(`${NAMES[kind]} ${job.result.id} finished`, 'success');
      reload(kind, job.result.id);
    } else if (job.status === 'failed') {
      addLog(`${NAMES[kind]} failed: ${job.error}`, 'error');
    }
  };
  const analysisJob = useJob(jobIds.analysis, finished('analysis'));
  const trainingJob = useJob(jobIds.training, finished('training'));
  const strategyJob = useJob(jobIds.strategy, finished('strategy'));

  const startJob = useCallback(async (kind, body) => {
    setJobErrors((current) => ({ ...current, [kind]: '' }));
    try {
      const started = await api.pipelineStart(kind, body);
      setJobIds((current) => ({ ...current, [kind]: started.id }));
      addLog(`Started: ${started.title}`);
      return started;
    } catch (e) {
      setJobErrors((current) => ({ ...current, [kind]: e.message }));
      return null;
    }
  }, [addLog]);
  const clearJobError = useCallback((kind) => setJobErrors((current) => ({ ...current, [kind]: '' })), []);

  const value = useMemo(() => {
    const entry = (kind) => (lists[kind] || []).find((item) => item.id === selected[kind]) || null;
    return {
      options, lists, ready, selected, chosen, error, reload, select, remove, fetchDocument, choose, refreshOptions,
      // the list entries of the chain in view (null where a step has nothing yet)
      chain: { analysis: entry('analysis'), training: entry('training'), strategy: entry('strategy') },
      jobs: { analysis: analysisJob, training: trainingJob, strategy: strategyJob }, jobErrors, startJob, clearJobError,
      clearError: () => setError(''),
    };
  }, [options, lists, ready, selected, chosen, error, reload, select, remove, fetchDocument, choose, refreshOptions,
    analysisJob, trainingJob, strategyJob, jobErrors, startJob, clearJobError]);

  return <PipelineContext.Provider value={value}>{children}</PipelineContext.Provider>;
}

/** The pipeline state shared by the step tabs. */
export function usePipeline() {
  return useContext(PipelineContext);
}

/**
 * The background job of one step ('analysis', 'training', 'strategy'). It keeps running, and is
 * followed, while other tabs are open: { job, busy, start(body), error, clearError }.
 */
export function useStepJob(kind) {
  const { jobs, jobErrors, startJob, clearJobError } = useContext(PipelineContext);
  const job = jobs[kind];
  return {
    job,
    busy: Boolean(job) && (job.status === 'queued' || job.status === 'running'),
    start: (body) => startJob(kind, body),
    error: jobErrors[kind] || '',
    clearError: () => clearJobError(kind),
  };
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
