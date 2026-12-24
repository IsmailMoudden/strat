import { useEffect, useRef, useState } from "react";

export function useSize<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      const { width, height } = e.contentRect;
      setSize((s) => (Math.abs(s.w - width) < 1 && Math.abs(s.h - height) < 1 ? s : { w: Math.floor(width), h: Math.floor(height) }));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, size] as const;
}

/** Fetch on demand with loading/error state; `run` returns the promise. */
export function useAsync<T, A extends unknown[]>(fn: (...a: A) => Promise<T>) {
  const [state, set] = useState<{ data?: T; error?: string; loading: boolean }>({ loading: false });
  const seq = useRef(0);
  const run = async (...a: A) => {
    const id = ++seq.current;
    set((s) => ({ ...s, loading: true, error: undefined }));
    try {
      const data = await fn(...a);
      if (id === seq.current) set({ data, loading: false });
      return data;
    } catch (e) {
      if (id === seq.current) set((s) => ({ ...s, loading: false, error: (e as Error).message }));
      return undefined;
    }
  };
  return { ...state, run };
}

export function useKey(handler: (e: KeyboardEvent) => void) {
  const h = useRef(handler);
  h.current = handler;
  useEffect(() => {
    const f = (e: KeyboardEvent) => h.current(e);
    window.addEventListener("keydown", f);
    return () => window.removeEventListener("keydown", f);
  }, []);
}

export const isTyping = (e: KeyboardEvent) => {
  const t = e.target as HTMLElement;
  return t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
};
