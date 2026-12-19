import { Lock } from 'lucide-react';
import type { ReactNode } from 'react';
import { Link, Navigate, Outlet, useLocation } from 'react-router-dom';
import type { Permission } from '../api/types';
import { BrandMark } from '../components/AuthLayout';
import { Page } from '../components/Layout';
import { Button } from '../components/ui';
import { useAuth } from './AuthContext';

function FullPageStatus({ children }: { children: ReactNode }) {
  return (
    <div className="auth-page">
      <div className="boot" role="status">
        <BrandMark size={40} />
        {children}
      </div>
    </div>
  );
}

/** Signed-in people only; everyone else goes to sign in and comes back afterwards. */
export function RequireAuth() {
  const { status, refresh } = useAuth();
  const location = useLocation();
  if (status === 'loading') {
    return (
      <FullPageStatus>
        <span className="spinner" aria-hidden />
        <span className="sr-only">Loading</span>
      </FullPageStatus>
    );
  }
  if (status === 'error') {
    return (
      <FullPageStatus>
        <p>We couldn't reach ChainCast. Check your connection.</p>
        <Button variant="primary" onClick={() => void refresh()}>
          Try again
        </Button>
      </FullPageStatus>
    );
  }
  if (status === 'signed-out') {
    const next = location.pathname + location.search;
    return <Navigate to={next === '/' ? '/login' : `/login?next=${encodeURIComponent(next)}`} replace />;
  }
  return <Outlet />;
}

/** A business must be selected; people without one are sent to onboarding. */
export function RequireBusiness() {
  const { me } = useAuth();
  if (!me?.business) return <Navigate to="/onboarding" replace />;
  return <Outlet />;
}

/** Hides a whole page from roles that can't use it. The server enforces the same rule. */
export function RequirePerm({ perm, title, children }: { perm: Permission; title: string; children: ReactNode }) {
  const { can } = useAuth();
  if (can(perm)) return <>{children}</>;
  return (
    <Page title={title}>
      <div className="notfound">
        <div>
          <Lock size={28} aria-hidden style={{ color: 'var(--ink-3)' }} />
          <h2>This page isn't part of your role.</h2>
          <p className="muted" style={{ margin: '6px 0 14px' }}>
            Ask the business owner if you need access.
          </p>
          <Link className="btn btn-primary" to="/">
            Go to dashboard
          </Link>
        </div>
      </div>
    </Page>
  );
}
