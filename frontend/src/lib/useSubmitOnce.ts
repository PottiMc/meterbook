import { useCallback, useRef } from "react";

/**
 * Guards an action against double clicks and double submits.
 *
 * `disabled={mutation.isPending}` only takes effect after the next render, so a fast second
 * click still starts a second request. The ref here is set synchronously: while the promise
 * returned by `action` is pending, further calls are ignored.
 *
 *   const once = useSubmitOnce();
 *   <button onClick={() => once(() => mutation.mutateAsync(data))}>
 */
export function useSubmitOnce() {
  const running = useRef(false);
  return useCallback(<T,>(action: () => Promise<T> | T): Promise<T | undefined> => {
    if (running.current) return Promise.resolve(undefined);
    running.current = true;
    let result: Promise<T> | T;
    try {
      result = action();
    } catch (e) {
      running.current = false;
      throw e;
    }
    return Promise.resolve(result).then(
      (value) => {
        running.current = false;
        return value;
      },
      (error) => {
        running.current = false;
        throw error;
      },
    );
  }, []);
}
