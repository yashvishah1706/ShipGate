import { useCallback, useEffect, useRef, useState } from "react";

// Fetch with loading, error and a retry the user can trigger. Ignores results
// that arrive after the component has moved on (no state updates on stale data).
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const seq = useRef(0);
  const run = useCallback(() => {
    const id = ++seq.current;
    setLoading(true);
    setError(null);
    fn().then((d) => { if (id === seq.current) setData(d); })
      .catch((e: Error) => { if (id === seq.current) setError(e.message || "Request failed"); })
      .finally(() => { if (id === seq.current) setLoading(false); });
  }, deps);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(run, [run]);
  return { data, error, loading, retry: run };
}
