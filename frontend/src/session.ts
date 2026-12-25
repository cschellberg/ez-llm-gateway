// The signed-in user's API key and details, kept in localStorage.
import { useSyncExternalStore } from 'react'

export type Role = 'admin' | 'user'

export interface Session {
  email: string
  role: Role
  apiKey: string
  passwordChangeRequired: boolean
}

const STORAGE_KEY = 'ezlg.session'
const listeners = new Set<() => void>()
let cachedRaw: string | null | undefined
let cachedSession: Session | null = null

function readRaw(): string | null {
  try {
    return window.localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

function getSnapshot(): Session | null {
  const raw = readRaw()
  if (raw !== cachedRaw) {
    cachedRaw = raw
    try {
      cachedSession = raw ? (JSON.parse(raw) as Session) : null
    } catch {
      cachedSession = null
    }
  }
  return cachedSession
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  // Keep tabs in sync when another tab signs in or out.
  window.addEventListener('storage', listener)
  return () => {
    listeners.delete(listener)
    window.removeEventListener('storage', listener)
  }
}

function notify() {
  listeners.forEach((listener) => listener())
}

export function saveSession(session: Session) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(session))
  } catch {
    // Storage unavailable (e.g. blocked); the user stays signed out.
  }
  notify()
}

export function updateSession(changes: Partial<Session>) {
  const current = getSnapshot()
  if (current) saveSession({ ...current, ...changes })
}

export function clearSession() {
  try {
    window.localStorage.removeItem(STORAGE_KEY)
  } catch {
    // Nothing to clear.
  }
  notify()
}

export function useSession(): Session | null {
  return useSyncExternalStore(subscribe, getSnapshot)
}
