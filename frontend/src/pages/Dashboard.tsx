import { AlertTriangle, ArrowRight, Info, OctagonAlert, PackageCheck, Package, Receipt, Truck, Users } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Dashboard, Insight, Permission, StockStatus } from '../api/types';
import { ChartCard, ChartTooltip, GRID, Legend, SERIES, TICK } from '../components/charts';
import { Page } from '../components/Layout';
import {
  Card,
  Delta,
  EmptyState,
  ErrorState,
  LoadingBlock,
  STATUS_META,
  Segmented,
  Skeleton,
  StatusBadge,
} from '../components/ui';
import { date, dec1, int, money, moneyCompact, pct, shortDate } from '../lib/format';
import { useApi } from '../lib/useApi';
import { useState } from 'react';
import { useAuth } from '../auth/AuthContext';

const PERIODS = [
  { value: 7, label: '7 days' },
  { value: 30, label: '30 days' },
  { value: 90, label: '90 days' },
];

function Kpi({ label, value, foot }: { label: string; value: string; foot: React.ReactNode }) {
  return (
    <div className="card kpi">
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      <div className="kpi-foot">{foot}</div>
    </div>
  );
}

function HealthCard({ health }: { health: Dashboard['inventory_health'] }) {
  const order: StockStatus[] = ['healthy', 'low_stock', 'out_of_stock', 'overstock', 'no_demand'];
  const total = order.reduce((s, k) => s + health[k], 0) || 1;
  return (
    <Card title="Inventory health" description="Active products by stock status">
      <div className="health-bar" role="img" aria-label={order.map((k) => `${STATUS_META[k].label}: ${health[k]}`).join(', ')}>
        {order
          .filter((k) => health[k] > 0)
          .map((k) => (
            <span key={k} style={{ width: `${(health[k] / total) * 100}%`, background: STATUS_META[k].color }} />
          ))}
      </div>
      <ul className="health-list">
        {order.map((k) => (
          <li key={k}>
            <Link to={`/inventory?status=${k}`}>
              <StatusBadge status={k} />
              <span className="value">{health[k]}</span>
              <span className="muted xs" style={{ width: 38, textAlign: 'right' }}>
                {pct((health[k] / total) * 100, 0)}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}

const INSIGHT_META = {
  critical: { icon: <OctagonAlert size={16} />, bg: 'var(--critical-soft)', fg: 'var(--critical-ink)' },
  warning: { icon: <AlertTriangle size={16} />, bg: 'var(--warning-soft)', fg: 'var(--warning-ink)' },
  info: { icon: <Info size={16} />, bg: 'var(--info-soft)', fg: 'var(--info-ink)' },
};

export function InsightList({ insights }: { insights: Insight[] }) {
  if (!insights.length)
    return (
      <EmptyState icon={<PackageCheck size={28} />} title="Nothing needs your attention">
        Stock levels, suppliers and demand are all within normal ranges.
      </EmptyState>
    );
  return (
    <div>
      {insights.map((i) => (
        <div className="insight" key={i.title}>
          <div className="insight-icon" style={{ background: INSIGHT_META[i.severity].bg, color: INSIGHT_META[i.severity].fg }}>
            {INSIGHT_META[i.severity].icon}
            <span className="sr-only">{i.severity}</span>
          </div>
          <div>
            <h4>{i.title}</h4>
            <p>{i.detail}</p>
            <Link to={i.action.href}>
              {i.action.label} <ArrowRight size={12} style={{ verticalAlign: -1 }} />
            </Link>
          </div>
        </div>
      ))}
    </div>
  );
}

function DashboardSkeleton() {
  return (
    <div className="stack">
      <div className="grid grid-kpi">
        {[0, 1, 2, 3].map((i) => (
          <div className="card kpi" key={i}>
            <Skeleton width={90} height={14} />
            <Skeleton width={140} height={30} style={{ marginTop: 10 }} />
            <Skeleton width={110} height={12} style={{ marginTop: 10 }} />
          </div>
        ))}
      </div>
      <div className="card card-body">
        <LoadingBlock rows={8} label="Loading dashboard" />
      </div>
    </div>
  );
}

const FIRST_STEPS: { perm: Permission; to: string; icon: React.ReactNode; title: string; text: string }[] = [
  {
    perm: 'manage_catalog',
    to: '/suppliers',
    icon: <Truck size={20} />,
    title: 'Add your suppliers',
    text: 'Who you buy from and how many days their deliveries take.',
  },
  {
    perm: 'manage_catalog',
    to: '/inventory',
    icon: <Package size={20} />,
    title: 'Add your products',
    text: 'Name, cost, selling price and how many you have in stock today.',
  },
  {
    perm: 'record_sales',
    to: '/sales',
    icon: <Receipt size={20} />,
    title: 'Record sales',
    text: 'Enter sales as they happen, or import past sales from a CSV file.',
  },
  {
    perm: 'manage_team',
    to: '/team',
    icon: <Users size={20} />,
    title: 'Invite your team',
    text: 'Give managers and staff their own sign-in with the right access.',
  },
];

/** Shown instead of empty charts until a business has products or sales. */
function GettingStarted() {
  const { me, can } = useAuth();
  const steps = FIRST_STEPS.filter((s) => can(s.perm));
  return (
    <Card
      title={`Let's set up ${me?.business?.name ?? 'your business'}`}
      description="Forecasts, reorder suggestions and reports appear here once you have products and a few sales."
    >
      {can('manage_catalog') ? (
        <ol className="first-steps">
          {steps.map((step, i) => (
            <li key={step.to}>
              <Link to={step.to} className="first-step">
                <span className="first-step-icon" aria-hidden>
                  {step.icon}
                </span>
                <span>
                  <strong>
                    {i + 1}. {step.title}
                  </strong>
                  <small>{step.text}</small>
                </span>
                <ArrowRight size={16} aria-hidden />
              </Link>
            </li>
          ))}
        </ol>
      ) : (
        <EmptyState icon={<Package size={28} />} title="No products yet">
          An owner or manager needs to add this business's products before you can record sales.
        </EmptyState>
      )}
    </Card>
  );
}

export function DashboardPage() {
  const [days, setDays] = useState(30);
  const { data, error, loading, refreshing, reload } = useApi<Dashboard>('/api/dashboard', { days });
  const { can } = useAuth();
  const showInsights = can('view_analytics');
  const insights = useApi<Insight[]>(showInsights ? '/api/reports/insights' : null);
  const firstRun = !!data && data.kpis.active_products === 0 && !data.revenue_trend.some((d) => d.revenue > 0);

  return (
    <Page
      title="Dashboard"
      subtitle={data ? `Sales through ${date(data.sales_through)}` : undefined}
      actions={firstRun ? undefined : <Segmented label="Reporting period" options={PERIODS} value={days} onChange={setDays} />}
    >
      {error && !data ? (
        <ErrorState error={error} onRetry={reload} />
      ) : loading || !data ? (
        <DashboardSkeleton />
      ) : firstRun ? (
        <GettingStarted />
      ) : (
        <div className={`stack ${refreshing ? 'refreshing' : ''}`}>
          <div className="grid grid-kpi">
            <Kpi
              label="Revenue"
              value={money(data.kpis.revenue)}
              foot={
                <>
                  <Delta value={data.kpis.revenue_change_pct} /> vs previous {days} days
                </>
              }
            />
            <Kpi
              label="Units sold"
              value={int(data.kpis.units)}
              foot={
                <>
                  <Delta value={data.kpis.units_change_pct} /> vs previous {days} days
                </>
              }
            />
            <Kpi
              label="Gross margin"
              value={pct(data.kpis.gross_margin_pct)}
              foot={
                <>
                  <Delta value={data.kpis.gross_margin_change_pts} suffix=" pts" /> vs previous {days} days
                </>
              }
            />
            <Kpi
              label="Inventory value (at cost)"
              value={money(data.kpis.inventory_value)}
              foot={
                <>
                  {data.kpis.active_products} active products
                  {data.kpis.stock_alerts > 0 && (
                    <Link to="/inventory?status=low_stock" style={{ color: 'var(--critical-ink)', fontWeight: 550 }}>
                      · {data.kpis.stock_alerts} stock alerts
                    </Link>
                  )}
                </>
              }
            />
          </div>

          <div className="grid grid-main-side">
            <ChartCard
              title="Revenue trend"
              description={`Daily revenue, last ${Math.max(days, 90)} days`}
              legend={
                <Legend
                  items={[
                    { label: 'Daily revenue', color: SERIES[0] },
                    { label: '7-day average', color: SERIES[1], kind: 'line' },
                  ]}
                />
              }
              chart={
                <div className="chart" style={{ height: 280 }}>
                  <ResponsiveContainer>
                    <ComposedChart data={data.revenue_trend} margin={{ top: 4, right: 8, left: 0, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis
                        dataKey="date"
                        tickFormatter={shortDate}
                        tick={TICK}
                        tickLine={false}
                        axisLine={{ stroke: GRID }}
                        minTickGap={40}
                      />
                      <YAxis tickFormatter={moneyCompact} tick={TICK} tickLine={false} axisLine={false} width={56} />
                      <Tooltip
                        cursor={{ fill: 'rgba(0,0,0,0.04)' }}
                        content={<ChartTooltip labelFormatter={(l) => date(l)} valueFormatter={(v) => money(v)} />}
                      />
                      <Bar
                        dataKey="revenue"
                        name="Daily revenue"
                        fill={SERIES[0]}
                        fillOpacity={0.45}
                        radius={[2, 2, 0, 0]}
                        isAnimationActive={false}
                      />
                      <Line
                        dataKey="avg_7d"
                        name="7-day average"
                        stroke={SERIES[1]}
                        strokeWidth={2}
                        dot={false}
                        isAnimationActive={false}
                      />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              }
              table={
                <table className="table table-compact">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th className="num">Revenue</th>
                      <th className="num">7-day average</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...data.revenue_trend].reverse().map((r) => (
                      <tr key={r.date}>
                        <td>{date(r.date)}</td>
                        <td className="num">{money(r.revenue)}</td>
                        <td className="num">{money(r.avg_7d)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              }
            />
            <HealthCard health={data.inventory_health} />
          </div>

          <div className="grid grid-2">
            <ChartCard
              title="Revenue by category"
              description={`Last ${days} days`}
              chart={
                data.sales_by_category.length ? (
                  <div className="chart" style={{ height: Math.max(180, data.sales_by_category.length * 44) }}>
                    <ResponsiveContainer>
                      <BarChart
                        data={data.sales_by_category}
                        layout="vertical"
                        margin={{ top: 0, right: 16, left: 0, bottom: 0 }}
                        barCategoryGap={10}
                      >
                        <CartesianGrid horizontal={false} stroke={GRID} />
                        <XAxis type="number" tickFormatter={moneyCompact} tick={TICK} tickLine={false} axisLine={false} />
                        <YAxis type="category" dataKey="category" tick={TICK} tickLine={false} axisLine={false} width={150} />
                        <Tooltip
                          cursor={{ fill: 'rgba(0,0,0,0.04)' }}
                          content={<ChartTooltip valueFormatter={(v) => money(v)} />}
                        />
                        <Bar dataKey="revenue" name="Revenue" fill={SERIES[0]} radius={[0, 4, 4, 0]} isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <EmptyState title="No sales in this period" />
                )
              }
              table={
                <table className="table table-compact">
                  <thead>
                    <tr>
                      <th>Category</th>
                      <th className="num">Units</th>
                      <th className="num">Revenue</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.sales_by_category.map((c) => (
                      <tr key={c.category}>
                        <td>{c.category}</td>
                        <td className="num">{int(c.units)}</td>
                        <td className="num">{money(c.revenue)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              }
            />
            <Card title="Top products" description={`By revenue, last ${days} days`} flush>
              {data.top_products.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Product</th>
                        <th className="num">Units</th>
                        <th className="num">Revenue</th>
                        <th>Stock</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.top_products.map((p) => (
                        <tr key={p.product_id}>
                          <td>
                            <div className="cell-title">{p.name}</div>
                            <div className="cell-sub mono">{p.sku}</div>
                          </td>
                          <td className="num">{int(p.units)}</td>
                          <td className="num">{money(p.revenue)}</td>
                          <td>
                            <StatusBadge status={p.status} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState title="No sales in this period" />
              )}
            </Card>
          </div>

          <div className={showInsights ? 'grid grid-2' : 'stack'}>
            {showInsights && (
              <Card title="Insights" description="Findings from your current data" flush>
                {insights.error ? (
                  <div className="card-body">
                    <ErrorState error={insights.error} onRetry={insights.reload} />
                  </div>
                ) : insights.data ? (
                  <InsightList insights={insights.data} />
                ) : (
                  <div className="card-body">
                    <LoadingBlock rows={4} label="Loading insights" />
                  </div>
                )}
              </Card>
            )}
            <Card
              title="Needs attention"
              description="Out of stock or below reorder point"
              flush
              footer={
                can('manage_purchasing') ? (
                  <Link to="/reorder" className="small">
                    Open reorder planner <ArrowRight size={12} style={{ verticalAlign: -1 }} />
                  </Link>
                ) : (
                  <Link to="/inventory?status=low_stock" className="small">
                    View low stock <ArrowRight size={12} style={{ verticalAlign: -1 }} />
                  </Link>
                )
              }
            >
              {data.attention.length ? (
                <div className="table-wrap">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>Product</th>
                        <th className="num">On hand</th>
                        <th className="num">Days left</th>
                        <th className="num">On order</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.attention.map((a) => (
                        <tr key={a.product_id}>
                          <td>
                            <div className="cell-title">{a.name}</div>
                            <StatusBadge status={a.status} />
                          </td>
                          <td className="num">{int(a.stock_on_hand)}</td>
                          <td className="num">{a.days_of_cover === null ? '—' : dec1(a.days_of_cover)}</td>
                          <td className="num">{a.on_order ? int(a.on_order) : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <EmptyState icon={<PackageCheck size={28} />} title="All products are above their reorder point" />
              )}
            </Card>
          </div>
        </div>
      )}
    </Page>
  );
}
