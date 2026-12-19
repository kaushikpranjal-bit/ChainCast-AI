import { Download, PackageCheck } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { buildUrl } from '../api/client';
import type { AbcReport, Insight, MonthlySales, SlowMover, SupplierPerformance, ValuationReport } from '../api/types';
import { ChartCard, ChartTooltip, GRID, Legend, SERIES, TICK } from '../components/charts';
import { Page } from '../components/Layout';
import { Badge, Card, EmptyState, ErrorState, LoadingBlock, StatusBadge } from '../components/ui';
import { date, dec1, int, money, moneyCompact, monthLabel, pct } from '../lib/format';
import { type ApiState, useApi } from '../lib/useApi';
import { InsightList } from './Dashboard';

const TABS = [
  { id: 'insights', label: 'Insights' },
  { id: 'abc', label: 'ABC analysis', export: 'abc' },
  { id: 'valuation', label: 'Valuation', export: 'valuation' },
  { id: 'slow', label: 'Slow movers', export: 'slow-movers' },
  { id: 'suppliers', label: 'Supplier performance', export: 'suppliers' },
  { id: 'monthly', label: 'Monthly sales', export: 'monthly' },
] as const;
type TabId = (typeof TABS)[number]['id'];

function Loaded<T>({ state, children }: { state: ApiState<T>; children: (data: T) => React.ReactNode }) {
  if (state.error && !state.data) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (!state.data)
    return (
      <div className="card card-body">
        <LoadingBlock rows={8} label="Loading report" />
      </div>
    );
  return <div className={state.refreshing ? 'refreshing' : undefined}>{children(state.data)}</div>;
}

function InsightsTab() {
  const s = useApi<Insight[]>('/api/reports/insights');
  return (
    <Loaded state={s}>
      {(data) => (
        <Card title="Actionable insights" description="Generated from current stock, sales trends, supplier history and reorder needs" flush>
          <InsightList insights={data} />
        </Card>
      )}
    </Loaded>
  );
}

const ABC_TONE = { A: 'good', B: 'info', C: 'neutral' } as const;

function AbcTab() {
  const s = useApi<AbcReport>('/api/reports/abc', { days: 365 });
  return (
    <Loaded state={s}>
      {(data) => (
        <div className="stack">
          <div className="grid grid-kpi" style={{ gridTemplateColumns: 'repeat(3, minmax(0, 1fr))' }}>
            {data.summary.map((c) => (
              <div className="card kpi" key={c.class}>
                <div className="kpi-label">
                  <Badge tone={ABC_TONE[c.class]}>Class {c.class}</Badge>
                  {c.class === 'A' ? 'Top 80% of revenue' : c.class === 'B' ? 'Next 15%' : 'Remaining 5%'}
                </div>
                <div className="kpi-value">{c.products} products</div>
                <div className="kpi-foot">
                  {money(c.revenue)} · {pct(c.share_pct)} of revenue
                </div>
              </div>
            ))}
          </div>
          <Card title="Products ranked by 12-month revenue" description="Focus forecasting effort and safety stock on class A; review whether C items earn their shelf space." flush>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>Product</th>
                    <th>Class</th>
                    <th className="num">Units</th>
                    <th className="num">Revenue</th>
                    <th className="num">Share</th>
                    <th className="num">Cumulative</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((i, idx) => (
                    <tr key={i.product_id}>
                      <td className="muted num">{idx + 1}</td>
                      <td>
                        <div className="cell-title">{i.name}</div>
                        <div className="cell-sub">
                          <span className="mono">{i.sku}</span> · {i.category}
                        </div>
                      </td>
                      <td>
                        <Badge tone={ABC_TONE[i.class]}>{i.class}</Badge>
                      </td>
                      <td className="num">{int(i.units)}</td>
                      <td className="num">{money(i.revenue)}</td>
                      <td className="num">{pct(i.share_pct)}</td>
                      <td className="num">{pct(i.cumulative_pct)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </Loaded>
  );
}

function ValuationTab() {
  const s = useApi<ValuationReport>('/api/reports/valuation');
  return (
    <Loaded state={s}>
      {(data) => (
        <div className="stack">
          <div className="grid grid-kpi">
            <div className="card kpi">
              <div className="kpi-label">Value at cost</div>
              <div className="kpi-value">{money(data.totals.cost_value)}</div>
              <div className="kpi-foot">{int(data.totals.units)} units on hand</div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Value at retail</div>
              <div className="kpi-value">{money(data.totals.retail_value)}</div>
              <div className="kpi-foot">At current selling prices</div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Potential gross profit</div>
              <div className="kpi-value">{money(data.totals.retail_value - data.totals.cost_value)}</div>
              <div className="kpi-foot">If all stock sells at list price</div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Excess stock value</div>
              <div className="kpi-value" style={{ color: data.totals.excess_value > 0 ? 'var(--warning-ink)' : undefined }}>
                {money(data.totals.excess_value)}
              </div>
              <div className="kpi-foot">{pct((data.totals.excess_value / (data.totals.cost_value || 1)) * 100)} of inventory at cost</div>
            </div>
          </div>
          <ChartCard
            title="Inventory value by category"
            description="At cost; excess is stock above the order-up-to level or with no recent demand"
            legend={
              <Legend
                items={[
                  { label: 'Working stock', color: SERIES[0] },
                  { label: 'Excess stock', color: SERIES[1] },
                ]}
              />
            }
            chart={
              <div className="chart" style={{ height: Math.max(200, data.categories.length * 48) }}>
                <ResponsiveContainer>
                  <BarChart
                    data={data.categories.map((c) => ({ ...c, working: c.cost_value - c.excess_value }))}
                    layout="vertical"
                    margin={{ top: 0, right: 16, left: 0, bottom: 0 }}
                    barCategoryGap={10}
                  >
                    <CartesianGrid horizontal={false} stroke={GRID} />
                    <XAxis type="number" tickFormatter={moneyCompact} tick={TICK} tickLine={false} axisLine={false} />
                    <YAxis type="category" dataKey="category" tick={TICK} tickLine={false} axisLine={false} width={150} />
                    <Tooltip cursor={{ fill: 'rgba(0,0,0,0.04)' }} content={<ChartTooltip valueFormatter={(v) => money(v)} />} />
                    <Bar dataKey="working" name="Working stock" stackId="v" fill={SERIES[0]} stroke="#fff" strokeWidth={2} isAnimationActive={false} />
                    <Bar dataKey="excess_value" name="Excess stock" stackId="v" fill={SERIES[1]} stroke="#fff" strokeWidth={2} radius={[0, 4, 4, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            }
            table={
              <table className="table table-compact">
                <thead>
                  <tr>
                    <th>Category</th>
                    <th className="num">Products</th>
                    <th className="num">Units</th>
                    <th className="num">Cost value</th>
                    <th className="num">Retail value</th>
                    <th className="num">Excess value</th>
                  </tr>
                </thead>
                <tbody>
                  {data.categories.map((c) => (
                    <tr key={c.category}>
                      <td>{c.category}</td>
                      <td className="num">{c.products}</td>
                      <td className="num">{int(c.units)}</td>
                      <td className="num">{money(c.cost_value)}</td>
                      <td className="num">{money(c.retail_value)}</td>
                      <td className="num">{money(c.excess_value)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            }
          />
        </div>
      )}
    </Loaded>
  );
}

function SlowTab() {
  const s = useApi<SlowMover[]>('/api/reports/slow-movers');
  return (
    <Loaded state={s}>
      {(data) => (
        <Card
          title="Slow-moving and dead stock"
          description={data.length ? `${money(data.reduce((a, r) => a + r.stock_value, 0))} tied up across ${data.length} products` : undefined}
          flush
        >
          {data.length === 0 ? (
            <EmptyState icon={<PackageCheck size={28} />} title="No slow movers">
              Every product with stock is selling at a healthy rate.
            </EmptyState>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Status</th>
                    <th className="num">On hand</th>
                    <th className="num">Days of cover</th>
                    <th className="num">Value at cost</th>
                    <th>Last sale</th>
                  </tr>
                </thead>
                <tbody>
                  {data.map((r) => (
                    <tr key={r.product_id}>
                      <td>
                        <div className="cell-title">{r.name}</div>
                        <div className="cell-sub">
                          <span className="mono">{r.sku}</span> · {r.category}
                        </div>
                      </td>
                      <td>
                        <StatusBadge status={r.status} />
                      </td>
                      <td className="num">{int(r.stock_on_hand)}</td>
                      <td className="num">{r.days_of_cover === null ? '—' : dec1(r.days_of_cover)}</td>
                      <td className="num">{money(r.stock_value)}</td>
                      <td className="nowrap">
                        {r.last_sale_date ? (
                          <>
                            {date(r.last_sale_date)} <span className="muted small">({r.days_since_last_sale} days ago)</span>
                          </>
                        ) : (
                          <span className="muted">No sales in 12 months</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}
    </Loaded>
  );
}

function SuppliersTab() {
  const s = useApi<SupplierPerformance[]>('/api/reports/suppliers');
  return (
    <Loaded state={s}>
      {(data) => (
        <Card title="Supplier delivery performance" description="From received purchase orders: on time means received on or before the expected date" flush>
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Supplier</th>
                  <th className="num">Orders received</th>
                  <th className="num">On time</th>
                  <th className="num">Quoted lead time</th>
                  <th className="num">Actual lead time</th>
                  <th className="num">Total spend</th>
                  <th className="num">Open orders</th>
                </tr>
              </thead>
              <tbody>
                {data.map((r) => {
                  const gap = r.avg_actual_lead_time_days !== null ? r.avg_actual_lead_time_days - r.quoted_lead_time_days : null;
                  return (
                    <tr key={r.supplier_id}>
                      <td>
                        <div className="cell-title">{r.name}</div>
                        <div className="cell-sub">{r.country ?? '—'}</div>
                      </td>
                      <td className="num">{r.orders_received}</td>
                      <td className="num">
                        {r.on_time_rate_pct === null ? '—' : r.on_time_rate_pct < 80 ? <Badge tone="critical">{pct(r.on_time_rate_pct, 0)}</Badge> : pct(r.on_time_rate_pct, 0)}
                      </td>
                      <td className="num">{r.quoted_lead_time_days} d</td>
                      <td className="num">
                        {r.avg_actual_lead_time_days === null ? '—' : `${dec1(r.avg_actual_lead_time_days)} d`}
                        {gap !== null && gap > 1 && <div className="xs" style={{ color: 'var(--critical-ink)' }}>+{dec1(gap)} d vs quote</div>}
                      </td>
                      <td className="num">{money(r.spend_total)}</td>
                      <td className="num">{r.open_orders ? `${r.open_orders} · ${money(r.open_order_value)}` : '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </Loaded>
  );
}

function MonthlyTab() {
  const s = useApi<MonthlySales[]>('/api/reports/monthly', { months: 12 });
  return (
    <Loaded state={s}>
      {(data) => (
        <ChartCard
          title="Monthly revenue and gross profit"
          description="Last 12 months; the current month is month to date"
          legend={
            <Legend
              items={[
                { label: 'Revenue', color: SERIES[0] },
                { label: 'Gross profit', color: SERIES[2] },
              ]}
            />
          }
          chart={
            <div className="chart" style={{ height: 300 }}>
              <ResponsiveContainer>
                <BarChart data={data} margin={{ top: 4, right: 8, left: 0, bottom: 0 }} barGap={2}>
                  <CartesianGrid vertical={false} stroke={GRID} />
                  <XAxis dataKey="month" tickFormatter={monthLabel} tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
                  <YAxis tickFormatter={moneyCompact} tick={TICK} tickLine={false} axisLine={false} width={56} />
                  <Tooltip cursor={{ fill: 'rgba(0,0,0,0.04)' }} content={<ChartTooltip labelFormatter={monthLabel} valueFormatter={(v) => money(v)} />} />
                  <Bar dataKey="revenue" name="Revenue" fill={SERIES[0]} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                  <Bar dataKey="gross_profit" name="Gross profit" fill={SERIES[2]} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          }
          table={
            <table className="table table-compact">
              <thead>
                <tr>
                  <th>Month</th>
                  <th className="num">Units</th>
                  <th className="num">Revenue</th>
                  <th className="num">Gross profit</th>
                  <th className="num">Margin</th>
                </tr>
              </thead>
              <tbody>
                {data.map((m) => (
                  <tr key={m.month}>
                    <td>{monthLabel(m.month)}</td>
                    <td className="num">{int(m.units)}</td>
                    <td className="num">{money(m.revenue)}</td>
                    <td className="num">{money(m.gross_profit)}</td>
                    <td className="num">{pct(m.revenue ? (m.gross_profit / m.revenue) * 100 : null)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          }
        />
      )}
    </Loaded>
  );
}

export function ReportsPage() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.id === params.get('tab'))?.id ?? 'insights') as TabId;
  const current = TABS.find((t) => t.id === tab)!;
  return (
    <Page
      title="Reports"
      subtitle="Analysis to act on"
      actions={
        'export' in current ? (
          <a className="btn" href={buildUrl(`/api/reports/${current.export}/export.csv`)} download>
            <Download size={15} /> Export CSV
          </a>
        ) : undefined
      }
    >
      <div className="stack">
        <div className="tabs" role="tablist" aria-label="Reports">
          {TABS.map((t) => (
            <button key={t.id} role="tab" className="tab" aria-selected={tab === t.id} onClick={() => setParams(t.id === 'insights' ? {} : { tab: t.id }, { replace: true })}>
              {t.label}
            </button>
          ))}
        </div>
        <div role="tabpanel" aria-label={current.label}>
          {tab === 'insights' && <InsightsTab />}
          {tab === 'abc' && <AbcTab />}
          {tab === 'valuation' && <ValuationTab />}
          {tab === 'slow' && <SlowTab />}
          {tab === 'suppliers' && <SuppliersTab />}
          {tab === 'monthly' && <MonthlyTab />}
        </div>
      </div>
    </Page>
  );
}
