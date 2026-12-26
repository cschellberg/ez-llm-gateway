// Minimal client-side routing: three screens don't need a routing library.
import { useSyncExternalStore } from 'react'

const listeners = new Set<() => void>()

function subscribe(listener: () => void) {
  listeners.add(listener)
  window.addEventListener('popstate', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('popstate', listener)
  }
}

/** Go to `path`. The screen there can show `notice` (e.g. "Saved.") by reading it with currentNotice(). */
export function navigate(path: string, notice?: string) {
  if (path !== window.location.pathname) {
    window.history.pushState(notice ? { notice } : null, '', path)
  }
  listeners.forEach((listener) => listener())
}

/** The notice passed to navigate() for the current screen, if any. */
export function currentNotice(): string | null {
  return (window.history.state as { notice?: string } | null)?.notice ?? null
}

/** Forget the notice, so that reloading or coming back doesn't show it again. */
export function clearNotice() {
  if (currentNotice() !== null) window.history.replaceState(null, '')
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname)
}
