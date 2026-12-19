import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { ForecastResult, InventoryRow, Paged } from '../api/types';
import { ChartCard, ChartTooltip, GRID, Legend, SERIES, TICK } from '../components/charts';
import { Page } from '../components/Layout';
import { Card, Delta, ErrorState, LoadingBlock, Segmented } from '../components/ui';
import { date, dec1, int, pct, shortDate } from '../lib/format';
import { useApi } from '../lib/useApi';

const HORIZONS = [
  { value: 14, label: '14 days' },
  { value: 30, label: '30 days' },
  { value: 60, label: '60 days' },
  { value: 90, label: '90 days' },
];
const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

function accuracyLabel(wape: number | null): { text: string; tone: string } {
  if (wape === null) return { text: 'Not enough history', tone: 'var(--ink-3)' };
  if (wape <= 0.25) return { text: 'Good', tone: 'var(--good-ink)' };
  if (wape <= 0.45) return { text: 'Fair', tone: 'var(--warning-ink)' };
  return { text: 'Low — demand is erratic', tone: 'var(--critical-ink)' };
}

export function ForecastPage() {
  const [params, setParams] = useSearchParams();
  const product = params.get('product') ?? '';
  const category = params.get('category') ?? '';
  const horizon = Number(params.get('horizon') ?? 30);
  const products = useApi<Paged<InventoryRow>>('/api/products', { page_size: 200, sort: 'name' });
  const categories = useApi<string[]>('/api/products/categories');
  const fc = useApi<ForecastResult>('/api/forecast', { product_id: product, category, horizon, history_days: 120 });

  const update = (next: Record<string, string>) => {
    const p = new URLSearchParams(params);
    for (const [k, v] of Object.entries(next)) {
      if (v) p.set(k, v);
      else p.delete(k);
    }
    setParams(p, { replace: true });
  };

  const scopeValue = product ? `p:${product}` : category ? `c:${category}` : '';
  const chartData = useMemo(() => {
    if (!fc.data) return [];
    const hist = fc.data.history.map((h) => ({ date: h.date, actual: h.actual }));
    const last = hist[hist.length - 1];
    const fut = fc.data.forecast.map((f) => ({ date: f.date, forecast: f.forecast, band: [f.lower, f.upper] as [number, number] }));
    // Join the forecast line to the last actual so the two read as one timeline.
    if (last) Object.assign(hist[hist.length - 1], { forecast: last.actual });
    return [...hist, ...fut];
  }, [fc.data]);

  const weekly = useMemo(() => {
    if (!fc.data) return [];
    const out: { start: string; forecast: number; lower: number; upper: number }[] = [];
    for (let i = 0; i < fc.data.forecast.length; i += 7) {
      const chunk = fc.data.forecast.slice(i, i + 7);
      out.push({
        start: chunk[0].date,
        forecast: chunk.reduce((s, c) => s + c.forecast, 0),
        lower: chunk.reduce((s, c) => s + c.lower, 0),
        upper: chunk.reduce((s, c) => s + c.upper, 0),
      });
    }
    return out;
  }, [fc.data]);

  const d = fc.data;
  const acc = d ? accuracyLabel(d.accuracy.wape) : null;
  const firstForecastDate = d?.forecast[0]?.date;

  return (
    <Page
      title="Demand forecast"
      subtitle="Seasonal exponential smoothing on daily unit sales"
      actions={<Segmented label="Forecast horizon" options={HORIZONS} value={horizon} onChange={(v) => update({ horizon: String(v) })} />}
    >
      <div className="stack">
        <div className="toolbar">
          <label className="label" htmlFor="fc-scope">
            Forecast for
          </label>
          <select
            id="fc-scope"
            className="select"
            style={{ minWidth: 280, maxWidth: 360 }}
            value={scopeValue}
            onChange={(e) => {
              const v = e.target.value;
              update({ product: v.startsWith('p:') ? v.slice(2) : '', category: v.startsWith('c:') ? v.slice(2) : '' });
            }}
          >
            <option value="">All products</option>
            <optgroup label="Categories">
              {categories.data?.map((c) => (
                <option key={c} value={`c:${c}`}>
                  {c}
                </option>
              ))}
            </optgroup>
            <optgroup label="Products">
              {products.data?.items.map((p) => (
                <option key={p.id} value={`p:${p.id}`}>
                  {p.name} ({p.sku})
                </option>
              ))}
            </optgroup>
          </select>
        </div>

        {fc.error && !d ? (
          <ErrorState error={fc.error} onRetry={fc.reload} />
        ) : !d ? (
          <div className="card card-body">
            <LoadingBlock rows={10} label="Building forecast" />
          </div>
        ) : (
          <div className={`stack ${fc.refreshing ? 'refreshing' : ''}`}>
            <div className="grid grid-kpi">
              <div className="card kpi">
                <div className="kpi-label">Forecast, next {horizon} days</div>
                <div className="kpi-value">{int(d.total_forecast)} units</div>
                <div className="kpi-foot">{d.scope.label}</div>
              </div>
              <div className="card kpi">
                <div className="kpi-label">Forecast daily rate</div>
                <div className="kpi-value">{dec1(d.avg_daily_forecast)}</div>
                <div className="kpi-foot">vs {dec1(d.recent_avg_daily)} a day over the last 4 weeks</div>
              </div>
              <div className="card kpi">
                <div className="kpi-label">4-week trend</div>
                <div className="kpi-value">
                  <Delta value={d.trend_pct} />
                </div>
                <div className="kpi-foot">Last 28 days vs the 28 before</div>
              </div>
              <div className="card kpi">
                <div className="kpi-label">Backtest error (WAPE)</div>
                <div className="kpi-value">{d.accuracy.wape === null ? '—' : pct(d.accuracy.wape * 100, 0)}</div>
                <div className="kpi-foot">
                  <span style={{ color: acc!.tone, fontWeight: 600 }}>{acc!.text}</span>
                  {d.accuracy.baseline_wape !== null && <span>· naive baseline {pct(d.accuracy.baseline_wape * 100, 0)}</span>}
                </div>
              </div>
            </div>

            <ChartCard
              title={`${d.scope.label}: units per day`}
              description="Last 120 days of actual sales and the forecast with an 80% prediction interval"
              legend={
                <Legend
                  items={[
                    { label: 'Actual units', color: SERIES[0], kind: 'line' },
                    { label: 'Forecast', color: SERIES[1], kind: 'line' },
                    { label: '80% interval', color: SERIES[1], kind: 'band' },
                  ]}
                />
              }
              chart={
                <div className="chart" style={{ height: 320 }}>
                  <ResponsiveContainer>
                    <ComposedChart data={chartData} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis dataKey="date" tickFormatter={shortDate} tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={48} />
                      <YAxis tick={TICK} tickLine={false} axisLine={false} allowDecimals={false} width={48} />
                      <Tooltip
                        content={
                          <ChartTooltip
                            labelFormatter={(l) => date(l)}
                            hideKeys={['band']}
                            valueFormatter={(v, key) => (key === 'actual' ? int(v) : dec1(v))}
                          />
                        }
                      />
                      {firstForecastDate && <ReferenceLine x={firstForecastDate} stroke="#9aa3ad" label={{ value: 'Today', position: 'insideTopLeft', fill: '#666', fontSize: 11 }} />}
                      <Area dataKey="band" name="80% interval" stroke="none" fill={SERIES[1]} fillOpacity={0.16} isAnimationActive={false} />
                      <Line dataKey="actual" name="Actual" stroke={SERIES[0]} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls={false} />
                      <Line dataKey="forecast" name="Forecast" stroke={SERIES[1]} strokeWidth={2} dot={false} isAnimationActive={false} />
                    </ComposedChart>
                  </ResponsiveContainer>
                </div>
              }
              table={
                <table className="table table-compact">
                  <thead>
                    <tr>
                      <th>Week starting</th>
                      <th className="num">Forecast units</th>
                      <th className="num">Low (80%)</th>
                      <th className="num">High (80%)</th>
                    </tr>
                  </thead>
                  <tbody>
                    {weekly.map((w) => (
                      <tr key={w.start}>
                        <td>{date(w.start)}</td>
                        <td className="num">{int(w.forecast)}</td>
                        <td className="num">{int(w.lower)}</td>
                        <td className="num">{int(w.upper)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              }
            />

            <div className="grid grid-2">
              <Card title="Weekly demand pattern" description="Relative demand by weekday (1.0 = average day)">
                <div className="chart" style={{ height: 200 }}>
                  <ResponsiveContainer>
                    <BarChart data={d.weekday_profile.map((v, i) => ({ day: WEEKDAYS[i], index: v }))} margin={{ top: 4, right: 4, left: -18, bottom: 0 }}>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis dataKey="day" tick={TICK} tickLine={false} axisLine={{ stroke: GRID }} />
                      <YAxis tick={TICK} tickLine={false} axisLine={false} domain={[0, 'auto']} />
                      <ReferenceLine y={1} stroke="#9aa3ad" />
                      <Tooltip cursor={{ fill: 'rgba(0,0,0,0.04)' }} content={<ChartTooltip valueFormatter={(v) => `${v.toFixed(2)}×`} />} />
                      <Bar dataKey="index" name="Demand index" fill={SERIES[0]} radius={[4, 4, 0, 0]} isAnimationActive={false} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </Card>
              <Card title="How this forecast works">
                <div className="stack small" style={{ gap: 10, color: 'var(--ink-2)' }}>
                  <p>
                    Daily sales are split into a weekday pattern and an underlying level and trend. The level and trend are updated with damped exponential smoothing, so recent weeks count most and
                    trends flatten out rather than growing forever.
                  </p>
                  <p>
                    Accuracy is measured by hiding the last {d.accuracy.holdout_days || 28} days, forecasting them, and comparing with what actually sold. WAPE is the total absolute error as a
                    share of units sold; lower is better. The naive baseline simply repeats the previous week.
                  </p>
                  <p>Reorder points and the simulator use this same forecast, so every screen works from the same demand numbers.</p>
                </div>
              </Card>
            </div>
          </div>
        )}
      </div>
    </Page>
  );
}
