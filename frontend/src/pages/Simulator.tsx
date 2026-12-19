import { FlaskConical, Play } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ApiError, api } from '../api/client';
import type { Scenario, SimulationResult, Supplier } from '../api/types';
import { ChartCard, ChartTooltip, GRID, Legend, SERIES, TICK } from '../components/charts';
import { Page } from '../components/Layout';
import { Badge, Button, Card, EmptyState, ErrorState, Field, Segmented } from '../components/ui';
import { date, int, money, moneyCompact, pct, shortDate } from '../lib/format';
import { useApi } from '../lib/useApi';

const DEFAULT: Scenario = { demand_change_pct: 30, demand_category: null, supplier_delay_days: 0, delayed_supplier_id: null, horizon_days: 60 };

const PRESETS: { label: string; scenario: Partial<Scenario> }[] = [
  { label: 'Holiday spike (+40%)', scenario: { demand_change_pct: 40, demand_category: null, supplier_delay_days: 0, delayed_supplier_id: null } },
  { label: 'Supplier 2 weeks late', scenario: { demand_change_pct: 0, demand_category: null, supplier_delay_days: 14, delayed_supplier_id: null } },
  { label: 'Spike + delay', scenario: { demand_change_pct: 25, demand_category: null, supplier_delay_days: 10, delayed_supplier_id: null } },
  { label: 'Demand slump (−30%)', scenario: { demand_change_pct: -30, demand_category: null, supplier_delay_days: 0, delayed_supplier_id: null } },
];

function Compare({ label, base, scen, format, worseWhenHigher = true }: { label: string; base: number; scen: number; format: (v: number) => string; worseWhenHigher?: boolean }) {
  const changed = base !== scen;
  const worse = worseWhenHigher ? scen > base : scen < base;
  return (
    <div className="card kpi">
      <div className="kpi-label">{label}</div>
      <div className="compare" style={{ marginTop: 6 }}>
        <span className="kpi-value" style={{ marginTop: 0, color: changed ? (worse ? 'var(--critical-ink)' : 'var(--good-ink)') : undefined }}>
          {format(scen)}
        </span>
        {changed && <span className="from">{format(base)}</span>}
      </div>
      <div className="kpi-foot">{changed ? `Baseline ${format(base)}` : 'No change from baseline'}</div>
    </div>
  );
}

export function SimulatorPage() {
  const [form, setForm] = useState<Scenario>(DEFAULT);
  const [result, setResult] = useState<SimulationResult | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [showAll, setShowAll] = useState(false);
  const categories = useApi<string[]>('/api/products/categories');
  const suppliers = useApi<Supplier[]>('/api/suppliers');
  const demandInvalid = Number.isNaN(form.demand_change_pct) || form.demand_change_pct < -90 || form.demand_change_pct > 500;
  const delayInvalid = !Number.isInteger(form.supplier_delay_days) || form.supplier_delay_days < 0 || form.supplier_delay_days > 180;

  async function run(e?: FormEvent, scenario: Scenario = form) {
    e?.preventDefault();
    if (demandInvalid || delayInvalid) return;
    setRunning(true);
    setError(null);
    try {
      setResult(await api.post<SimulationResult>('/api/simulate', scenario));
      setShowAll(false);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, 'Simulation failed'));
    } finally {
      setRunning(false);
    }
  }

  const s = result?.summary;
  return (
    <Page title="What-if simulator" subtitle="Stress-test your current reorder policy">
      <div className="scenario-grid">
        <Card title="Scenario">
          <form className="stack" style={{ gap: 16 }} onSubmit={run} noValidate>
            <div>
              <div className="label" style={{ marginBottom: 6 }}>
                Presets
              </div>
              <div className="chips">
                {PRESETS.map((p) => (
                  <button
                    type="button"
                    className="chip"
                    key={p.label}
                    onClick={() => {
                      const next = { ...form, ...p.scenario };
                      setForm(next);
                      run(undefined, next);
                    }}
                  >
                    {p.label}
                  </button>
                ))}
              </div>
            </div>
            <Field label={`Demand change: ${form.demand_change_pct > 0 ? '+' : ''}${form.demand_change_pct}%`} htmlFor="sim-demand" error={demandInvalid ? 'Enter −90% to +500%' : undefined}>
              <div className="row" style={{ flexWrap: 'nowrap' }}>
                <input
                  className="range"
                  type="range"
                  min={-90}
                  max={200}
                  step={5}
                  value={Math.min(form.demand_change_pct, 200)}
                  onChange={(e) => setForm({ ...form, demand_change_pct: Number(e.target.value) })}
                  aria-label="Demand change slider"
                />
                <input
                  id="sim-demand"
                  className="input"
                  type="number"
                  min={-90}
                  max={500}
                  style={{ width: 84 }}
                  value={Number.isNaN(form.demand_change_pct) ? '' : form.demand_change_pct}
                  onChange={(e) => setForm({ ...form, demand_change_pct: e.target.value === '' ? NaN : Number(e.target.value) })}
                  aria-invalid={demandInvalid}
                />
              </div>
            </Field>
            <Field label="Apply demand change to" htmlFor="sim-category">
              <select id="sim-category" className="select" value={form.demand_category ?? ''} onChange={(e) => setForm({ ...form, demand_category: e.target.value || null })}>
                <option value="">All categories</option>
                {categories.data?.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </Field>
            <Field label="Supplier delay (days)" htmlFor="sim-delay" error={delayInvalid ? 'Enter 0–180 days' : undefined} hint="Added to open orders and to new orders' lead time">
              <input
                id="sim-delay"
                className="input"
                type="number"
                min={0}
                max={180}
                step={1}
                value={Number.isNaN(form.supplier_delay_days) ? '' : form.supplier_delay_days}
                onChange={(e) => setForm({ ...form, supplier_delay_days: e.target.value === '' ? NaN : Number(e.target.value) })}
                aria-invalid={delayInvalid}
              />
            </Field>
            <Field label="Delayed supplier" htmlFor="sim-supplier">
              <select
                id="sim-supplier"
                className="select"
                value={form.delayed_supplier_id ?? ''}
                disabled={!form.supplier_delay_days}
                onChange={(e) => setForm({ ...form, delayed_supplier_id: e.target.value ? Number(e.target.value) : null })}
              >
                <option value="">All suppliers</option>
                {suppliers.data?.map((sup) => (
                  <option key={sup.id} value={sup.id}>
                    {sup.name}
                  </option>
                ))}
              </select>
            </Field>
            <div className="field">
              <span className="label">Horizon</span>
              <Segmented
                label="Simulation horizon"
                value={form.horizon_days}
                onChange={(v) => setForm({ ...form, horizon_days: v })}
                options={[
                  { value: 30, label: '30 days' },
                  { value: 60, label: '60 days' },
                  { value: 90, label: '90 days' },
                ]}
              />
            </div>
            <Button type="submit" variant="primary" icon={<Play size={15} />} loading={running} disabled={demandInvalid || delayInvalid}>
              Run simulation
            </Button>
            <p className="xs muted">
              Both runs use forecast demand, current stock, open purchase orders and each product's current reorder point. The baseline keeps demand and lead times as they are.
            </p>
          </form>
        </Card>

        <div className="stack">
          {error && <ErrorState error={error} onRetry={() => run()} />}
          {!result ? (
            <div className="card">
              <EmptyState icon={<FlaskConical size={30} />} title="Run a scenario to see its impact">
                Pick a preset or set your own demand change and supplier delay, then run the simulation.
              </EmptyState>
            </div>
          ) : (
            <div className={`stack ${running ? 'refreshing' : ''}`}>
              <div className="grid grid-kpi">
                <Compare label="Products stocking out" base={s!.baseline_stockouts} scen={s!.scenario_stockouts} format={int} />
                <Compare label="Lost revenue" base={s!.baseline_lost_revenue} scen={s!.scenario_lost_revenue} format={(v) => money(v)} />
                <div className="card kpi">
                  <div className="kpi-label">Mitigation buy</div>
                  <div className="kpi-value">{money(s!.mitigation_cost)}</div>
                  <div className="kpi-foot">Extra stock to order now to cover the gap</div>
                </div>
                <div className="card kpi">
                  <div className="kpi-label">Too late to fully protect</div>
                  <div className="kpi-value">{int(s!.too_late_to_order)}</div>
                  <div className="kpi-foot">Stock out before a new order can arrive</div>
                </div>
              </div>

              <ChartCard
                title="Products in stock"
                description={`Share of ${s!.products_evaluated} active products with stock each day`}
                legend={
                  <Legend
                    items={[
                      { label: 'Baseline', color: SERIES[0], kind: 'line' },
                      { label: 'Scenario', color: SERIES[1], kind: 'line' },
                    ]}
                  />
                }
                chart={
                  <div className="chart" style={{ height: 260 }}>
                    <ResponsiveContainer>
                      <LineChart data={result.timeline} margin={{ top: 4, right: 12, left: -8, bottom: 0 }}>
                        <CartesianGrid vertical={false} stroke={GRID} />
                        <XAxis dataKey="date" tickFormatter={shortDate} tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={40} />
                        <YAxis tick={TICK} tickLine={false} axisLine={false} domain={[(min: number) => Math.max(0, Math.floor(min / 10) * 10 - 10), 100]} tickFormatter={(v) => `${v}%`} width={48} />
                        <Tooltip content={<ChartTooltip labelFormatter={(l) => date(l)} valueFormatter={(v) => pct(v)} />} />
                        <Line dataKey="baseline_in_stock_pct" name="Baseline" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
                        <Line dataKey="scenario_in_stock_pct" name="Scenario" stroke={SERIES[1]} strokeWidth={2} dot={false} isAnimationActive={false} />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                }
                table={
                  <table className="table table-compact">
                    <thead>
                      <tr>
                        <th>Date</th>
                        <th className="num">Baseline in stock</th>
                        <th className="num">Scenario in stock</th>
                        <th className="num">Cumulative lost revenue (scenario)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {result.timeline.map((t) => (
                        <tr key={t.date}>
                          <td>{date(t.date)}</td>
                          <td className="num">{pct(t.baseline_in_stock_pct)}</td>
                          <td className="num">{pct(t.scenario_in_stock_pct)}</td>
                          <td className="num">{money(t.scenario_lost_revenue)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                }
              />

              <Card
                title="Affected products"
                description="Ranked by lost revenue under the scenario. Expedite: stock runs out before a new order could arrive."
                flush
                footer={
                  result.products.length > 12 ? (
                    <Button size="sm" variant="ghost" onClick={() => setShowAll((v) => !v)}>
                      {showAll ? 'Show top 12' : `Show all ${result.products.length} products`}
                    </Button>
                  ) : undefined
                }
                actions={s!.additional_lost_revenue > 0 ? <Badge tone="critical">+{moneyCompact(s!.additional_lost_revenue)} at risk</Badge> : undefined}
              >
                {result.products.length === 0 ? (
                  <EmptyState title="No product runs out under this scenario" />
                ) : (
                  <div className="table-wrap">
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Product</th>
                          <th className="num">Daily demand</th>
                          <th>Stockout (baseline → scenario)</th>
                          <th className="num">Lost revenue</th>
                          <th className="num">Buy now</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(showAll ? result.products : result.products.slice(0, 12)).map((p) => (
                          <tr key={p.product_id}>
                            <td>
                              <div className="cell-title">{p.name}</div>
                              <div className="cell-sub">
                                {p.category} · {p.supplier_name ?? 'No supplier'} · {p.effective_lead_time_days}-day lead time
                              </div>
                            </td>
                            <td className="num nowrap">
                              {p.baseline_daily_demand === p.scenario_daily_demand ? p.baseline_daily_demand.toFixed(1) : `${p.baseline_daily_demand.toFixed(1)} → ${p.scenario_daily_demand.toFixed(1)}`}
                            </td>
                            <td className="nowrap">
                              {p.baseline_stockout_date ? shortDate(p.baseline_stockout_date) : 'None'} → <strong>{p.scenario_stockout_date ? shortDate(p.scenario_stockout_date) : 'None'}</strong>
                            </td>
                            <td className="num">{money(p.scenario_lost_revenue)}</td>
                            <td className="num">{p.extra_order_qty ? `${int(p.extra_order_qty)} · ${money(p.extra_order_cost)}` : '—'}</td>
                            <td>
                              {p.order_now_too_late ? (
                                <Badge tone="critical">Expedite</Badge>
                              ) : p.extra_order_qty ? (
                                <Badge tone="serious">Order by {p.order_by_date ? shortDate(p.order_by_date) : 'now'}</Badge>
                              ) : (
                                <Badge tone="neutral">Policy copes</Badge>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>
            </div>
          )}
        </div>
      </div>
    </Page>
  );
}
