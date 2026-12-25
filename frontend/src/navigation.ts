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

export function navigate(path: string) {
  if (path !== window.location.pathname) {
    window.history.pushState(null, '', path)
  }
  listeners.forEach((listener) => listener())
}

export function usePath(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname)
}
