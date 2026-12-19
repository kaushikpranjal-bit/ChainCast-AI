import {
  Boxes,
  ClipboardList,
  FileBarChart,
  FlaskConical,
  LayoutDashboard,
  LineChart,
  LogOut,
  MessageSquareText,
  MoreHorizontal,
  Receipt,
  RefreshCcw,
  Settings,
  Sparkles,
  Truck,
  Users,
} from 'lucide-react';
import { createContext, type ReactNode, useContext, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type { AssistantStatus, Me, Permission, Recommendations } from '../api/types';
import { ROLE_LABEL, useAuth } from '../auth/AuthContext';
import { useApi } from '../lib/useApi';
import { BrandMark } from './AuthLayout';
import { useToast } from './Toast';

const NavContext = createContext<{ reorderCount: number; refreshCounts: () => void }>({
  reorderCount: 0,
  refreshCounts: () => {},
});

export const useNavCounts = () => useContext(NavContext).refreshCounts;

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  badge?: 'reorder';
  perm?: Permission;
}

const NAV: { section: string; items: NavItem[] }[] = [
  {
    section: 'Overview',
    items: [{ to: '/', label: 'Dashboard', icon: <LayoutDashboard size={17} /> }],
  },
  {
    section: 'Operations',
    items: [
      { to: '/inventory', label: 'Inventory', icon: <Boxes size={17} /> },
      { to: '/sales', label: 'Sales', icon: <Receipt size={17} /> },
      { to: '/purchase-orders', label: 'Purchase orders', icon: <ClipboardList size={17} /> },
      { to: '/suppliers', label: 'Suppliers', icon: <Truck size={17} /> },
    ],
  },
  {
    section: 'Planning',
    items: [
      { to: '/reorder', label: 'Reorder planner', icon: <RefreshCcw size={17} />, badge: 'reorder', perm: 'manage_purchasing' },
      { to: '/forecast', label: 'Demand forecast', icon: <LineChart size={17} /> },
      { to: '/simulator', label: 'What-if simulator', icon: <FlaskConical size={17} />, perm: 'view_analytics' },
    ],
  },
  {
    section: 'Insights',
    items: [
      { to: '/reports', label: 'Reports', icon: <FileBarChart size={17} />, perm: 'view_analytics' },
      { to: '/assistant', label: 'Assistant', icon: <MessageSquareText size={17} /> },
    ],
  },
  {
    section: 'Business',
    items: [
      { to: '/team', label: 'Team', icon: <Users size={17} />, perm: 'manage_team' },
      { to: '/settings', label: 'Settings', icon: <Settings size={17} /> },
    ],
  },
];

/** The four most-used screens, as a tab bar on phones. "More" opens the full menu. */
const TABS: NavItem[] = [
  { to: '/', label: 'Home', icon: <LayoutDashboard size={20} /> },
  { to: '/inventory', label: 'Stock', icon: <Boxes size={20} /> },
  { to: '/sales', label: 'Sales', icon: <Receipt size={20} /> },
  { to: '/reorder', label: 'Reorder', icon: <RefreshCcw size={20} />, badge: 'reorder', perm: 'manage_purchasing' },
  { to: '/purchase-orders', label: 'Orders', icon: <ClipboardList size={20} /> },
];

function hoursLeft(iso: string | null): string {
  if (!iso) return '';
  const hours = Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 3_600_000));
  return hours <= 1 ? 'within the hour' : `in about ${hours} hours`;
}

function DemoBanner({ expiresAt }: { expiresAt: string | null }) {
  return (
    <div className="demo-banner" role="note">
      <Sparkles size={16} aria-hidden />
      <span>
        You're exploring a <strong>private sample shop</strong>. Changes are yours alone and it's deleted {hoursLeft(expiresAt)}.
      </span>
      <Link to="/signup" className="btn btn-sm btn-primary">
        Create your free account
      </Link>
    </div>
  );
}

function AccountPanel({ me }: { me: Me }) {
  const { setMe, signOut } = useAuth();
  const navigate = useNavigate();
  const notify = useToast();
  const switchTo = async (id: number) => {
    try {
      setMe(await api.post<Me>('/api/auth/switch', { business_id: id }));
      navigate('/');
    } catch {
      notify('Could not switch business', 'error');
    }
  };
  return (
    <div className="account">
      {me.memberships.length > 1 ? (
        <label className="account-switch">
          <span className="sr-only">Business</span>
          <select className="select" value={me.business?.id} onChange={(e) => void switchTo(Number(e.target.value))}>
            {me.memberships.map((m) => (
              <option key={m.business_id} value={m.business_id}>
                {m.business_name}
              </option>
            ))}
          </select>
        </label>
      ) : (
        <div className="account-business truncate">{me.business?.name}</div>
      )}
      <div className="account-user">
        <span className="truncate">
          {me.user.full_name}
          {me.role && <small> · {ROLE_LABEL[me.role]}</small>}
        </span>
        <button type="button" className="account-signout" onClick={() => void signOut()} aria-label="Sign out" title="Sign out">
          <LogOut size={16} />
        </button>
      </div>
    </div>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const { me, can } = useAuth();
  const recs = useApi<Recommendations>(can('manage_purchasing') ? '/api/recommendations' : null);
  const status = useApi<AssistantStatus>('/api/assistant/status');
  const critical = recs.data ? recs.data.counts.critical + recs.data.counts.high : 0;
  const visible = (item: NavItem) => !item.perm || can(item.perm);

  useEffect(() => setOpen(false), [location.pathname]);

  const llm = status.data?.llm;
  return (
    <NavContext.Provider value={{ reorderCount: critical, refreshCounts: recs.reload }}>
      <div className={`shell ${open ? 'nav-open' : ''}`}>
        <a className="skip-link" href="#main">
          Skip to content
        </a>
        <aside className="sidebar">
          <div className="brand">
            <BrandMark />
            <div>
              ChainCast AI
              <small>Inventory intelligence</small>
            </div>
          </div>
          <nav aria-label="Main navigation">
            {NAV.map((group) => (
              <div key={group.section}>
                <div className="nav-section">{group.section}</div>
                {group.items.filter(visible).map((item) => (
                  <NavLink key={item.to} to={item.to} end={item.to === '/'} className="nav-link">
                    {item.icon}
                    {item.label}
                    {item.badge === 'reorder' && critical > 0 && (
                      <span className="count" aria-label={`${critical} urgent`}>
                        {critical}
                      </span>
                    )}
                  </NavLink>
                ))}
              </div>
            ))}
          </nav>
          {me && <AccountPanel me={me} />}
          <div
            className="sidebar-foot"
            title={llm?.available ? `Answers phrased by ${llm.model}` : 'Answers are computed from rules; no LLM needed'}
          >
            <span className="dot" style={{ background: llm?.available ? '#5ed47a' : '#8796a6' }} aria-hidden />
            {status.data ? (llm?.available ? `Local AI: ${llm.model}` : 'Local AI offline · rules mode') : 'Checking AI status…'}
          </div>
        </aside>
        <div className="scrim" onClick={() => setOpen(false)} aria-hidden />
        <div className="main">
          {me?.business?.is_demo && <DemoBanner expiresAt={me.business.expires_at} />}
          {/* Remount pages when the business changes so nothing from the previous one lingers. */}
          <Outlet key={me?.business?.id} />
        </div>
        <nav className="tabbar" aria-label="Quick navigation">
          {TABS.filter(visible)
            .slice(0, 4)
            .map((item) => (
              <NavLink key={item.to} to={item.to} end={item.to === '/'} className="tab-link">
                <span className="tab-icon">
                  {item.icon}
                  {item.badge === 'reorder' && critical > 0 && <span className="tab-dot" aria-label={`${critical} urgent`} />}
                </span>
                {item.label}
              </NavLink>
            ))}
          <button
            type="button"
            className="tab-link"
            onClick={() => setOpen(true)}
            aria-expanded={open}
            aria-label="More: open the full menu"
          >
            <span className="tab-icon">
              <MoreHorizontal size={20} />
            </span>
            More
          </button>
        </nav>
      </div>
    </NavContext.Provider>
  );
}

export function Page({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  useEffect(() => {
    document.title = `${title} · ChainCast AI`;
  }, [title]);
  return (
    <>
      <header className="topbar">
        <div style={{ minWidth: 0 }}>
          <h1>{title}</h1>
        </div>
        {subtitle && <span className="subtitle truncate">{subtitle}</span>}
        {actions && <div className="topbar-actions">{actions}</div>}
      </header>
      <main id="main" className="content" tabIndex={-1}>
        {children}
      </main>
    </>
  );
}
