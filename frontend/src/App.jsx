import { Suspense, lazy, useLayoutEffect, useRef } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { AuthProvider } from './context/AuthContext';
import { ActivityProvider } from './context/ActivityContext';
import { AssistantProvider } from './context/AssistantContext';
import { ToastProvider } from './context/ToastContext';
import { LayoutProvider, useLayout } from './context/LayoutContext';
import { CensusProvider } from './context/CensusContext';
import { DeskProvider } from './context/DeskContext';
import { ChildrenProvider } from './context/ChildrenContext';
import { ConfirmProvider } from './context/ConfirmContext';
import { EVERY_ROLE, INSTRUMENT_MANAGERS, KEEPS_RECORDS } from './config/roles';
import ProtectedRoute from './components/ProtectedRoute';
import Sidebar from './components/Sidebar';
import AppHeader from './components/AppHeader';
import RightRail from './components/RightRail';
import AssistantPanel from './components/AssistantPanel';
import Login from './pages/Login';
import { getAccess } from './api/session';

// Each page's import, by the path that opens it.
const loadDashboard = () => import('./pages/Dashboard');
const loadChildren = () => import('./pages/Children');
const loadSchedule = () => import('./pages/Schedule');
const loadReport = () => import('./pages/Report');
const loadChildReport = () => import('./pages/ChildProgressReport');
const loadMonitoring = () => import('./pages/Monitoring');
const loadAgencySummary = () => import('./pages/AgencySummary');
const loadSettings = () => import('./pages/Settings');
const loadUsers = () => import('./pages/Users');
const loadMyProfile = () => import('./pages/MyProfile');
const loadInstruments = () => import('./pages/Instruments');
const loadPreAssessment = () => import('./pages/PreAssessment');
const loadAuditTrail = () => import('./pages/AuditTrail');
const CHUNK_AT = {
  '/': loadDashboard, '/children': loadChildren, '/schedule': loadSchedule,
  '/reports': loadReport, '/reports/summary': loadAgencySummary, '/monitoring': loadMonitoring,
  '/settings': loadSettings, '/users': loadUsers, '/profile': loadMyProfile,
  '/instruments': loadInstruments, '/pre-assessment': loadPreAssessment, '/activity': loadAuditTrail,
};
// A signed-in tab's page is fetched while the server says who it is, not after,
// and the busiest screens once it has settled. Nothing is shown any sooner than
// before; a failure here is the route's to report.
if (getAccess()) {
  const path = window.location.pathname.replace(/(.)\/$/, '$1');
  (path.startsWith('/report/child/') ? loadChildReport : CHUNK_AT[path])?.().catch(() => {});
  if (!navigator.connection?.saveData) {
    setTimeout(() => [loadDashboard, loadChildren, loadSchedule]
      .forEach((load) => load().catch(() => {})), 4000);
  }
}

// Each screen is its own chunk, fetched when its route is first visited.
const Home = lazy(() => import('./pages/home/Home'));
const Dashboard = lazy(loadDashboard);
const Children = lazy(loadChildren);
const Report = lazy(loadReport);
const ChildProgressReport = lazy(loadChildReport);
const Monitoring = lazy(loadMonitoring);
const AgencySummary = lazy(loadAgencySummary);
const Settings = lazy(loadSettings);
const Users = lazy(loadUsers);
const MyProfile = lazy(loadMyProfile);
const Instruments = lazy(loadInstruments);
const PreAssessment = lazy(loadPreAssessment);
const Schedule = lazy(loadSchedule);
const Survey = lazy(() => import('./pages/Survey'));
const AuditTrail = lazy(loadAuditTrail);

function RouteLoading() {
  return (
    <div role="status" aria-live="polite" style={{ padding: 24, color: 'var(--text-muted)', fontSize: 14 }}>
      Loading&hellip;
    </div>
  );
}

/* The three-column shell.
 *
 * Chrome across the top, then a row of up to three columns on the app's own
 * ground: every destination on the left, the work in the middle, ambient
 * context on the right. How many of those columns exist is decided by
 * LayoutContext from the measured window width — see the note there for why
 * that is JavaScript and not a media query.
 *
 * The padding and the gap live HERE, not inside the screens. A screen that
 * pads itself cannot be put next to a rail without the two disagreeing about
 * the margin, which is how the old layout ended up with three different
 * gutters on three different pages.
 */
function Shell({ children }) {
  const layout = useLayout();
  // Every route renders its own Shell, but React reuses the one element across
  // them, so <main> kept the previous screen's scroll: a button at the foot of
  // the Dashboard opened Settings, or Users, half way down the page, with the
  // header and the first card scrolled away. A new screen starts at its top.
  // Only a change of PATH does it - an address that just gains a parameter
  // (?tab=, ?edit=) is the same screen and keeps its place.
  const { pathname } = useLocation();
  const main = useRef(null);
  useLayoutEffect(() => { main.current?.scrollTo({ top: 0 }); }, [pathname]);
  return (
    <div className="racco-shell" style={{ display: 'flex', flexDirection: 'column', height: '100%', overflow: 'hidden' }}>
      <div className="racco-wallpaper" aria-hidden="true" />
      <AppHeader />
      <div className={`racco-shell-row${layout.dockOpen ? ' is-dock-open' : ''}`} style={{ flex: 1, minHeight: 0, display: 'flex', gap: layout.gap, padding: layout.pad, overflow: 'hidden' }}>
        {layout.leftRailOn && <Sidebar />}
        <main ref={main} className="racco-scroll racco-bleed" style={{ flex: 1, minWidth: 0, overflowX: 'hidden', overflowY: 'auto' }}>
          <Suspense fallback={<RouteLoading />}>{children}</Suspense>
        </main>
        {layout.rightRailOn && <RightRail />}
        {/* Every protected screen. In the row so that, kept beside the page, it
            is a column of it; floating, it is fixed and takes no room. */}
        <AssistantPanel />
      </div>
    </div>
  );
}

// "/" is the public homepage for a signed-out visitor and the Dashboard for
// everyone else.
const homepage = (
  <Suspense fallback={<div className="racco-sky-wash racco-auth-wash" />}><Home /></Suspense>
);

function SignupRedirect() {
  const { search } = useLocation();
  const email = new URLSearchParams(search).get('email');
  return <Navigate to={email ? `/login?new=1&email=${encodeURIComponent(email)}` : '/login?new=1'} replace />;
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
      <ActivityProvider>
      <AssistantProvider>
      <ConfirmProvider>
        {/* Off: as a transition, an address change reaches a box bound to it late,
            and the Records search (?q=) then loses letters or moves the cursor. */}
        <BrowserRouter useTransitions={false}>
          {/* Both providers sit ABOVE the routes: the census feeds the right
              rail and the Dashboard from one request, and remounting it per
              route would re-fetch it on every click. */}
          <LayoutProvider>
          <CensusProvider>
          <DeskProvider>
          <ChildrenProvider>
          <Suspense fallback={<RouteLoading />}>
          <Routes>
          <Route path="/login" element={<Login />} />
          {/* One door: old sign-up links and bookmarks land on /login,
              opening on "new account" and keeping ?email= so the
              address is not retyped. */}
          <Route path="/signup" element={<SignupRedirect />} />
          {/* Public, token-gated child opinionnaire (opened via QR code). */}
          <Route path="/survey/:token" element={<Survey />} />
          <Route path="/" element={<ProtectedRoute guest={homepage}><Shell><Dashboard /></Shell></ProtectedRoute>} />
          {/* Terminated-case archive lives inside Records (Archived filter) — no separate route. */}
          <Route path="/children" element={<ProtectedRoute roles={EVERY_ROLE}><Shell><Children /></Shell></ProtectedRoute>} />
          <Route path="/instruments" element={<ProtectedRoute roles={INSTRUMENT_MANAGERS}><Shell><Instruments /></Shell></ProtectedRoute>} />
          <Route path="/pre-assessment" element={<ProtectedRoute roles={['Psychologist']}><Shell><PreAssessment /></Shell></ProtectedRoute>} />
          <Route path="/schedule" element={<ProtectedRoute roles={EVERY_ROLE}><Shell><Schedule /></Shell></ProtectedRoute>} />
          <Route path="/reports" element={<ProtectedRoute><Shell><Report /></Shell></ProtectedRoute>} />
          <Route path="/report/child/:id" element={<ProtectedRoute><Shell><ChildProgressReport /></Shell></ProtectedRoute>} />
          <Route path="/monitoring" element={<ProtectedRoute roles={EVERY_ROLE}><Shell><Monitoring /></Shell></ProtectedRoute>} />
          <Route path="/reports/summary" element={<ProtectedRoute roles={KEEPS_RECORDS}><Shell><AgencySummary /></Shell></ProtectedRoute>} />
          <Route path="/activity" element={<ProtectedRoute roles={EVERY_ROLE}><Shell><AuditTrail /></Shell></ProtectedRoute>} />
          <Route path="/users" element={<ProtectedRoute roles={['Administrator']}><Shell><Users /></Shell></ProtectedRoute>} />
          <Route path="/settings" element={<ProtectedRoute roles={['Administrator']}><Shell><Settings /></Shell></ProtectedRoute>} />
          {/* Your own profile. The ISA gets it too (1 Oct 2026): it holds the
              mobile number the Settings test text goes to, and without it an
              administrator could never verify one. */}
          <Route path="/profile" element={<ProtectedRoute roles={EVERY_ROLE}><Shell><MyProfile /></Shell></ProtectedRoute>} />
          {/* Anything unmatched — a stale bookmark, a typo, a link to a page a
              role cannot reach — lands on sign-in rather than rendering nothing. */}
          <Route path="*" element={<Navigate to="/login" replace />} />
          </Routes>
          </Suspense>
          </ChildrenProvider>
          </DeskProvider>
          </CensusProvider>
          </LayoutProvider>
        </BrowserRouter>
      </ConfirmProvider>
      </AssistantProvider>
      </ActivityProvider>
      </ToastProvider>
    </AuthProvider>
  );
}
