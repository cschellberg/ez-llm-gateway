import type { ComponentType } from 'react'
import { AddGatewayModelPage } from './pages/AddGatewayModelPage.tsx'
import { ChangePasswordPage } from './pages/ChangePasswordPage.tsx'
import { ChatPage } from './pages/ChatPage.tsx'
import { DashboardPage } from './pages/DashboardPage.tsx'
import { AddLlmModelPage, DuplicateLlmModelPage, EditLlmModelPage } from './pages/EditLlmModelPage.tsx'
import { AddProviderPage, EditProviderPage } from './pages/EditProviderPage.tsx'
import { GatewayModelsPage } from './pages/GatewayModelsPage.tsx'
import { LlmModelsPage } from './pages/LlmModelsPage.tsx'
import { LoginPage } from './pages/LoginPage.tsx'
import { ProvidersPage } from './pages/ProvidersPage.tsx'
import { RegisterPage } from './pages/RegisterPage.tsx'
import { Link } from './Link.tsx'
import { navigate, usePath } from './navigation.ts'
import { clearSession, useSession } from './session.ts'

const ROUTES: Record<string, ComponentType> = {
  '/login': LoginPage,
  '/register': RegisterPage,
  '/change-password': ChangePasswordPage,
  // Not /chat: Vite forwards that path to the backend.
  '/chat-window': ChatPage,
  // Admin only. Not /gateway-models: Vite forwards that prefix to the backend.
  '/admin/models': GatewayModelsPage,
  '/admin/models/add': AddGatewayModelPage,
  '/admin/llm-models': LlmModelsPage,
  '/admin/llm-models/add': AddLlmModelPage,
  '/admin/providers': ProvidersPage,
  '/admin/providers/add': AddProviderPage,
  '/admin/dashboard': DashboardPage,
}

const EDIT_LLM_MODEL = /^\/admin\/llm-models\/(\d+)$/
const DUPLICATE_LLM_MODEL = /^\/admin\/llm-models\/(\d+)\/duplicate$/
const EDIT_PROVIDER = /^\/admin\/providers\/(\d+)$/

export default function App() {
  const path = usePath()
  const session = useSession()
  const editMatch = EDIT_LLM_MODEL.exec(path)
  const duplicateMatch = DUPLICATE_LLM_MODEL.exec(path)
  const providerMatch = EDIT_PROVIDER.exec(path)
  const Page = ROUTES[path] ?? LoginPage

  const signOut = () => {
    clearSession()
    navigate('/login')
  }

  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">EZ LLM Gateway</span>
        <nav aria-label="Main">
          {!session && <Link to="/login">Log in</Link>}
          {!session && <Link to="/register">Register</Link>}
          {session && <Link to="/chat-window">Chat</Link>}
          {session?.role === 'admin' && <Link to="/admin/models">Gateway models</Link>}
          {session?.role === 'admin' && <Link to="/admin/llm-models">LLM models</Link>}
          {session?.role === 'admin' && <Link to="/admin/providers">Providers</Link>}
          {session?.role === 'admin' && <Link to="/admin/dashboard">Dashboard</Link>}
          {session && <Link to="/change-password">Change password</Link>}
        </nav>
        {session && (
          <div className="account">
            <span className="account-email" title={session.email}>
              {session.email}
            </span>
            <button type="button" className="secondary" onClick={signOut}>
              Sign out
            </button>
          </div>
        )}
      </header>
      <main>
        {editMatch ? (
          <EditLlmModelPage id={Number(editMatch[1])} />
        ) : duplicateMatch ? (
          <DuplicateLlmModelPage id={Number(duplicateMatch[1])} />
        ) : providerMatch ? (
          <EditProviderPage id={Number(providerMatch[1])} />
        ) : (
          <Page />
        )}
      </main>
    </div>
  )
}
