import { useCallback, useEffect, useState } from 'react';
import api from '../services/api';

/**
 * Every coin trading on Binance now, ranked by liquidity: { universe, loading, error, reload }.
 * It is read once when the view opens; a reload that fails keeps the previous answer.
 */
export function useMarketUniverse() {
  const [universe, setUniverse] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const reload = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      setUniverse(await api.marketUniverse());
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  return { universe, loading, error, reload };
}

export default useMarketUniverse;
