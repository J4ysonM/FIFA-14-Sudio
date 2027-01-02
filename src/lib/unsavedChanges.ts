import { useEffect, useSyncExternalStore } from 'react';

const dirtySources = new Map<string, boolean>();
const listeners = new Set<() => void>();
let cachedDirty = false;

function recomputeAndNotify() {
  let next = false;
  for (const v of dirtySources.values()) {
    if (v) {
      next = true;
      break;
    }
  }
  if (next !== cachedDirty) {
    cachedDirty = next;
    for (const cb of listeners) {
      cb();
    }
  }
}

export function setUnsavedSource(source: string, dirty: boolean): void {
  const prev = dirtySources.get(source) ?? false;
  if (prev === dirty) return;
  if (dirty) {
    dirtySources.set(source, true);
  } else {
    dirtySources.delete(source);
  }
  recomputeAndNotify();
}

export function clearAllUnsavedSources(): void {
  if (dirtySources.size === 0) return;
  dirtySources.clear();
  recomputeAndNotify();
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  return () => {
    listeners.delete(cb);
  };
}

function getSnapshot(): boolean {
  return cachedDirty;
}

export function useReportUnsaved(source: string, dirty: boolean): void {
  useEffect(() => {
    setUnsavedSource(source, dirty);
  }, [source, dirty]);

  useEffect(() => {
    return () => {
      setUnsavedSource(source, false);
    };
  }, [source]);
}

export function useHasUnsavedChanges(): boolean {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
