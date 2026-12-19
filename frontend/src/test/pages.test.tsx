import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { AppRoutes } from '../App';
import { AuthProvider } from '../auth/AuthContext';
import { ToastProvider } from '../components/Toast';
import { setCurrency } from '../lib/format';

type Handler = (url: URL, init?: RequestInit) => unknown;

const product = (over: Record<string, unknown> = {}) => ({
  id: 1,
  sku: 'AUD-1001',
  name: 'Wireless Earbuds Pro',
  category: 'Audio',
  unit_cost: 28.5,
  unit_price: 79,
  stock_on_hand: 12,
  min_order_qty: 50,
  target_days_of_cover: 30,
  supplier_id: 1,
  supplier_name: 'Brightway',
  is_active: true,
  avg_daily_demand: 9.5,
  days_of_cover: 1.3,
  reorder_point: 220,
  safety_stock: 30,
  on_order: 0,
  status: 'low_stock',
  stock_value: 342,
  lead_time_days: 21,
  ...over,
});

const recommendation = {
  product_id: 1,
  sku: 'AUD-1001',
  name: 'Wireless Earbuds Pro',
  category: 'Audio',
  supplier_id: 1,
  supplier_name: 'Brightway',
  stock_on_hand: 12,
  on_order: 0,
  reorder_point: 220,
  avg_daily_demand: 9.5,
  lead_time_days: 21,
  days_of_cover: 1.3,
  stockout_date: '2030-01-02',
  order_by_date: '2030-01-01',
  recommended_qty: 500,
  min_order_qty: 50,
  unit_cost: 28.5,
  estimated_cost: 14250,
  urgency: 'critical',
  reason: 'Stock runs out in 1 days',
};

const ALL_PERMISSIONS = [
  'view',
  'record_sales',
  'adjust_stock',
  'receive_orders',
  'manage_catalog',
  'manage_purchasing',
  'import_data',
  'view_analytics',
  'manage_team',
  'manage_business',
];
const STAFF_PERMISSIONS = ['view', 'record_sales', 'adjust_stock', 'receive_orders'];

const business = {
  id: 1,
  name: 'Test Traders',
  industry: 'Electronics',
  country: 'US',
  country_name: 'United States',
  currency: { code: 'USD', name: 'US dollar', symbol: '$', decimals: 2, featured: true },
  is_demo: false,
  expires_at: null,
};

const meAs = (role: 'owner' | 'staff', over: Record<string, unknown> = {}) => ({
  user: { id: 1, email: `${role}@shop.example`, full_name: 'Asha Rao', is_demo: false },
  business,
  role,
  permissions: role === 'owner' ? ALL_PERMISSIONS : STAFF_PERMISSIONS,
  memberships: [{ business_id: 1, business_name: 'Test Traders', role, is_demo: false }],
  ...over,
});

const config = {
  signup_enabled: true,
  demo_enabled: true,
  email_enabled: false,
  currencies: [
    { code: 'INR', name: 'Indian rupee', symbol: '₹', decimals: 2, featured: true },
    { code: 'USD', name: 'US dollar', symbol: '$', decimals: 2, featured: true },
    { code: 'AED', name: 'UAE dirham', symbol: 'AED ', decimals: 2, featured: true },
  ],
  countries: [
    { code: 'AE', name: 'United Arab Emirates', currency: 'AED' },
    { code: 'IN', name: 'India', currency: 'INR' },
  ],
  industries: ['Retail shop', 'Other'],
};

const unauthorized = () => new Response(JSON.stringify({ detail: 'Please sign in to continue' }), { status: 401 });

const calls: { method: string; path: string; body?: unknown; headers?: HeadersInit }[] = [];

function mockApi(overrides: Record<string, Handler> = {}) {
  const routes: Record<string, Handler> = {
    'GET /api/auth/me': () => meAs('owner'),
    'GET /api/auth/config': () => config,
    'GET /api/recommendations': () => ({
      items: [recommendation],
      total_cost: 14250,
      counts: { critical: 1, high: 0, medium: 0 },
    }),
    'GET /api/assistant/status': () => ({
      llm: { available: false, model: null, reason: 'unreachable' },
      examples: ['Which products are low on stock?'],
    }),
    'GET /api/products': () => ({ total: 1, page: 1, page_size: 25, items: [product()] }),
    'GET /api/products/categories': () => ['Audio'],
    'GET /api/suppliers': () => [],
    'GET /api/purchase-orders': () => ({
      total: 0,
      page: 1,
      page_size: 200,
      items: [],
      status_counts: { draft: 0, ordered: 0, received: 0, cancelled: 0 },
    }),
    'POST /api/purchase-orders/bulk': () => [{}],
    'POST /api/assistant/ask': () => ({
      intent: 'low_stock',
      answer: '1 product is at or below the reorder point.',
      table: { columns: ['Product', 'On hand'], rows: [['Wireless Earbuds Pro', 12]] },
      source: 'rules',
      suggestions: [],
    }),
    ...overrides,
  };
  calls.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string, init?: RequestInit) => {
      const url = new URL(input, 'http://localhost');
      const method = init?.method ?? 'GET';
      calls.push({
        method,
        path: url.pathname,
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
        headers: init?.headers,
      });
      const handler = routes[`${method} ${url.pathname}`];
      if (!handler) return new Response(JSON.stringify({ detail: 'Not mocked' }), { status: 404 });
      const result = handler(url, init);
      if (result instanceof Response) return result;
      return new Response(JSON.stringify(result), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }),
  );
}

function renderAt(path: string) {
  return render(
    <ToastProvider>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <AppRoutes />
        </MemoryRouter>
      </AuthProvider>
    </ToastProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
  setCurrency('USD', 'US');
});

describe('Inventory page', () => {
  it('lists products with status labels', async () => {
    mockApi();
    renderAt('/inventory');
    const row = (await screen.findByText('Wireless Earbuds Pro')).closest('tr')!;
    expect(within(row).getByText('Low stock')).toBeInTheDocument();
    expect(within(row).getByText('AUD-1001')).toBeInTheDocument();
  });

  it('shows an empty state when filters match nothing', async () => {
    mockApi({ 'GET /api/products': () => ({ total: 0, page: 1, page_size: 25, items: [] }) });
    renderAt('/inventory?status=overstock');
    expect(await screen.findByText('No products match these filters')).toBeInTheDocument();
  });

  it('shows a retryable error when the API fails', async () => {
    mockApi({ 'GET /api/products': () => new Response(JSON.stringify({ detail: 'boom' }), { status: 500 }) });
    renderAt('/inventory');
    expect(await screen.findByRole('alert')).toHaveTextContent('server ran into a problem');
    expect(screen.getByRole('button', { name: /retry/i })).toBeInTheDocument();
  });

  it('validates the add-product form before submitting', async () => {
    mockApi();
    const user = userEvent.setup();
    renderAt('/inventory');
    await user.click(await screen.findByRole('button', { name: 'Add product' }));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Add product' }));
    expect(await within(dialog).findByText(/Enter a product name/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });
});

describe('Reorder planner', () => {
  it('blocks quantities below the minimum order and creates drafts otherwise', async () => {
    mockApi();
    const user = userEvent.setup();
    renderAt('/reorder');
    const qty = await screen.findByRole('spinbutton', { name: /Order quantity for Wireless Earbuds Pro/ });
    const create = await screen.findByRole('button', { name: /Create 1 draft order/ });
    await user.clear(qty);
    await user.type(qty, '10');
    expect(create).toBeDisabled();
    await user.clear(qty);
    await user.type(qty, '100');
    expect(create).toBeEnabled();
    await user.click(create);
    await waitFor(() => expect(calls.find((c) => c.path === '/api/purchase-orders/bulk')).toBeTruthy());
    expect(calls.find((c) => c.path === '/api/purchase-orders/bulk')!.body).toEqual({
      items: [{ product_id: 1, quantity: 100 }],
    });
  });
});

describe('Assistant', () => {
  it('asks a question and renders the grounded answer with its table', async () => {
    mockApi();
    const user = userEvent.setup();
    renderAt('/assistant');
    await user.click(await screen.findByRole('button', { name: 'Which products are low on stock?' }));
    expect(await screen.findByText('1 product is at or below the reorder point.')).toBeInTheDocument();
    expect(screen.getByText('Computed from your data')).toBeInTheDocument();
    expect(screen.getAllByText('Wireless Earbuds Pro').length).toBeGreaterThan(0);
  });
});

describe('Routing', () => {
  it('renders a not-found page for unknown routes', async () => {
    mockApi();
    renderAt('/does-not-exist');
    expect(await screen.findByText("We couldn't find that page.")).toBeInTheDocument();
  });

  it('shows the urgent reorder count in navigation', async () => {
    mockApi();
    renderAt('/does-not-exist');
    expect((await screen.findAllByLabelText('1 urgent')).length).toBeGreaterThan(0);
  });
});

describe('Authentication', () => {
  it('sends signed-out visitors to sign in and returns them afterwards', async () => {
    let signedIn = false;
    mockApi({
      'GET /api/auth/me': () => (signedIn ? meAs('owner') : unauthorized()),
      'POST /api/auth/login': () => {
        signedIn = true;
        return meAs('owner');
      },
    });
    const user = userEvent.setup();
    renderAt('/inventory');
    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Email'), 'owner@shop.example');
    await user.type(screen.getByLabelText('Password'), 'a long password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByText('Wireless Earbuds Pro')).toBeInTheDocument();
    const login = calls.find((c) => c.path === '/api/auth/login')!;
    expect(login.body).toEqual({ email: 'owner@shop.example', password: 'a long password' });
    expect(login.headers).toMatchObject({ 'X-Requested-With': 'chaincast' });
  });

  it('shows the server message for a failed sign-in', async () => {
    mockApi({
      'GET /api/auth/me': unauthorized,
      'POST /api/auth/login': () => new Response(JSON.stringify({ detail: 'Incorrect email or password' }), { status: 401 }),
    });
    const user = userEvent.setup();
    renderAt('/login');
    await user.type(await screen.findByLabelText('Email'), 'x@shop.example');
    await user.type(screen.getByLabelText('Password'), 'wrong password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Incorrect email or password');
  });

  it('validates sign-up before calling the server', async () => {
    mockApi({ 'GET /api/auth/me': unauthorized });
    const user = userEvent.setup();
    renderAt('/signup');
    await user.type(await screen.findByLabelText('Email'), 'not-an-email');
    await user.type(screen.getByLabelText('Password'), 'short');
    await user.click(screen.getByRole('button', { name: 'Create account' }));
    expect(await screen.findByText('Enter your name')).toBeInTheDocument();
    expect(screen.getByText('Enter a valid email address')).toBeInTheDocument();
    expect(screen.getByText('Use at least 10 characters')).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/auth/signup')).toBe(false);
  });

  it('starts a private demo workspace', async () => {
    let started = false;
    mockApi({
      'GET /api/auth/me': () => (started ? meAs('owner') : unauthorized()),
      'POST /api/demo': () => {
        started = true;
        return meAs('owner', {
          business: { ...business, is_demo: true, expires_at: new Date(Date.now() + 86_400_000).toISOString() },
        });
      },
    });
    const user = userEvent.setup();
    renderAt('/login?next=/inventory');
    await user.click(await screen.findByRole('button', { name: 'Explore with sample data' }));
    expect(await screen.findByText(/private sample shop/)).toBeInTheDocument();
  });
});

describe('Roles', () => {
  it('hides actions and pages that staff cannot use', async () => {
    mockApi({ 'GET /api/auth/me': () => meAs('staff') });
    renderAt('/inventory');
    expect(await screen.findByText('Wireless Earbuds Pro')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Add product' })).not.toBeInTheDocument();
    const nav = within(screen.getByRole('navigation', { name: 'Main navigation' }));
    expect(nav.getByRole('link', { name: 'Sales' })).toBeInTheDocument();
    expect(nav.queryByRole('link', { name: /Reorder planner/ })).not.toBeInTheDocument();
    expect(nav.queryByRole('link', { name: 'Team' })).not.toBeInTheDocument();
    expect(nav.getByRole('link', { name: 'Settings' })).toBeInTheDocument();
    // Staff never ask for data their role can't see.
    expect(calls.some((c) => c.path === '/api/recommendations')).toBe(false);
  });

  it('explains when a page is outside your role', async () => {
    mockApi({ 'GET /api/auth/me': () => meAs('staff') });
    renderAt('/reports');
    expect(await screen.findByText("This page isn't part of your role.")).toBeInTheDocument();
  });
});

describe('First run', () => {
  const emptyDashboard = () => ({
    period_days: 30,
    as_of: '2026-12-19',
    sales_through: '2026-12-18',
    kpis: {
      revenue: 0,
      revenue_change_pct: null,
      units: 0,
      units_change_pct: null,
      gross_margin_pct: null,
      gross_margin_change_pts: null,
      inventory_value: 0,
      active_products: 0,
      stock_alerts: 0,
    },
    inventory_health: { healthy: 0, low_stock: 0, out_of_stock: 0, overstock: 0, no_demand: 0 },
    revenue_trend: [{ date: '2026-12-18', revenue: 0, avg_7d: 0 }],
    sales_by_category: [],
    sales_by_channel: [],
    top_products: [],
    attention: [],
  });

  it('guides a new business through its first steps instead of showing empty charts', async () => {
    mockApi({ 'GET /api/dashboard': emptyDashboard, 'GET /api/reports/insights': () => [] });
    renderAt('/');
    expect(await screen.findByText(/Let's set up/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Add your products/ })).toHaveAttribute('href', '/inventory');
    expect(screen.getByRole('link', { name: /Invite your team/ })).toHaveAttribute('href', '/team');
    expect(screen.queryByText('Revenue trend')).not.toBeInTheDocument();
    expect(screen.queryByRole('group', { name: 'Reporting period' })).not.toBeInTheDocument();
  });

  it('tells staff who to ask when there is nothing to sell yet', async () => {
    mockApi({ 'GET /api/auth/me': () => meAs('staff'), 'GET /api/dashboard': emptyDashboard });
    renderAt('/');
    expect(await screen.findByText('No products yet')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Invite your team/ })).not.toBeInTheDocument();
  });
});

describe('Onboarding', () => {
  it('sends people without a business to set one up, suggesting the country currency', async () => {
    mockApi({ 'GET /api/auth/me': () => meAs('owner', { business: null, role: null, permissions: [], memberships: [] }) });
    const user = userEvent.setup();
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Welcome, Asha' })).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText('Country'), 'IN');
    expect(screen.getByLabelText('Currency')).toHaveValue('INR');
    await user.click(screen.getByRole('button', { name: 'Create business' }));
    expect(await screen.findByText('Enter your business name')).toBeInTheDocument();
    expect(screen.getByText('Choose what your business does')).toBeInTheDocument();
  });
});

describe('Team', () => {
  it('creates an invitation and shows the link to share', async () => {
    mockApi({
      'GET /api/team': () => ({
        members: [
          {
            id: 1,
            user_id: 1,
            full_name: 'Asha Rao',
            email: 'owner@shop.example',
            role: 'owner',
            is_active: true,
            joined: null,
            is_you: true,
          },
        ],
        invitations: [],
        email_enabled: false,
      }),
      'POST /api/team/invitations': () => ({
        invite_url: 'http://app.test/invite#token=abc',
        email_sent: false,
        invitation: {
          id: 5,
          email: 'ravi@shop.example',
          role: 'manager',
          created_at: '',
          expires_at: '2030-01-01',
          invited_by: 'Asha',
        },
      }),
    });
    const user = userEvent.setup();
    renderAt('/team');
    await user.type(await screen.findByLabelText('Email'), 'ravi@shop.example');
    await user.click(screen.getByRole('radio', { name: /Manager/ }));
    await user.click(screen.getByRole('button', { name: 'Create invitation' }));
    const dialog = await screen.findByRole('dialog', { name: 'Invitation ready' });
    expect(within(dialog).getByLabelText('Invitation link')).toHaveValue('http://app.test/invite#token=abc');
    expect(calls.find((c) => c.path === '/api/team/invitations')!.body).toEqual({ email: 'ravi@shop.example', role: 'manager' });
  });
});
