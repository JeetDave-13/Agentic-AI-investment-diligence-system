import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { AppShell } from './components/layout/AppShell'
import { MarketingLayout } from './components/layout/MarketingLayout'
import { Spinner } from './components/ui/Feedback'
import Landing from './pages/Landing'
import { ContactPage, DocsPage, NotFoundPage, PrivacyPage, SignInPage, TermsPage } from './pages/InfoPages'

// Workspace screens load on demand so the landing page stays light.
const Dashboard = lazy(() => import('./pages/app/Dashboard'))
const NewAnalysis = lazy(() => import('./pages/app/NewAnalysis'))
const Pipeline = lazy(() => import('./pages/app/Pipeline'))
const Claims = lazy(() => import('./pages/app/Claims'))
const EvidencePage = lazy(() => import('./pages/app/EvidencePage'))
const Verification = lazy(() => import('./pages/app/Verification'))
const MemoPage = lazy(() => import('./pages/app/MemoPage'))

export default function App() {
  return (
    <Suspense fallback={<Spinner />}>
      <Routes>
        <Route element={<MarketingLayout />}>
          <Route index element={<Landing />} />
          <Route path="docs" element={<DocsPage />} />
          <Route path="contact" element={<ContactPage />} />
          <Route path="privacy" element={<PrivacyPage />} />
          <Route path="terms" element={<TermsPage />} />
          <Route path="signin" element={<SignInPage />} />
        </Route>

        <Route path="app" element={<AppShell />}>
          <Route index element={<Dashboard />} />
          <Route path="new" element={<NewAnalysis />} />
          <Route path="analyses/:id/pipeline" element={<Pipeline />} />
          <Route path="analyses/:id/claims" element={<Claims />} />
          <Route path="analyses/:id/evidence" element={<EvidencePage />} />
          <Route path="analyses/:id/verification" element={<Verification />} />
          <Route path="analyses/:id/memo" element={<MemoPage />} />
        </Route>

        <Route element={<MarketingLayout />}>
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
