import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api } from '../api/client';

type Query = Record<string, string | number | boolean | null | undefined>;

export interface ApiState<T> {
  data: T | undefined;
  error: ApiError | null;
  /** True only on the first load, when there is nothing to show yet. */
  loading: boolean;
  /** True while refetching with existing data on screen. */
  refreshing: boolean;
  reload: () => void;
}

/**
 * GET a resource and keep previous data visible while refetching, so the
 * layout never collapses into a skeleton after the first load.
 */
export function useApi<T>(path: string | null, query?: Query): ApiState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError | null>(null);
  const [pending, setPending] = useState(path !== null);
  const [tick, setTick] = useState(0);
  const key = path === null ? null : `${path}?${JSON.stringify(query ?? {})}`;
  const queryRef = useRef(query);
  queryRef.current = query;

  useEffect(() => {
    if (key === null || path === null) {
      setPending(false);
      return;
    }
    const controller = new AbortController();
    setPending(true);
    setError(null);
    api
      .get<T>(path, queryRef.current, controller.signal)
      .then((result) => {
        setData(result);
        setPending(false);
      })
      .catch((err: Error) => {
        if (err.name === 'AbortError') return;
        setError(err instanceof ApiError ? err : new ApiError(0, err.message));
        setPending(false);
      });
    return () => controller.abort();
  }, [key, path, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading: pending && data === undefined, refreshing: pending && data !== undefined, reload };
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), delay);
    return () => clearTimeout(id);
  }, [value, delay]);
  return debounced;
}
