import { ClipboardCheck, Download, PackageCheck } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ApiError, api, buildUrl } from '../api/client';
import type { POPage, Recommendations } from '../api/types';
import { Page, useNavCounts } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Badge, Button, Card, EmptyState, ErrorState, LoadingBlock, UrgencyBadge } from '../components/ui';
import { date, daysFromToday, dec1, int, money } from '../lib/format';
import { useApi } from '../lib/useApi';

export function ReorderPage() {
  const recs = useApi<Recommendations>('/api/recommendations');
  const drafts = useApi<POPage>('/api/purchase-orders', { status: 'draft', page_size: 200 });
  const [qty, setQty] = useState<Record<number, string>>({});
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [saving, setSaving] = useState(false);
  const notify = useToast();
  const navigate = useNavigate();
  const refreshCounts = useNavCounts();

  const draftFor = useMemo(() => {
    const m = new Map<number, number>();
    drafts.data?.items.forEach((d) => m.set(d.product_id, (m.get(d.product_id) ?? 0) + d.quantity));
    return m;
  }, [drafts.data]);

  // Default selection: everything without a pending draft.
  useEffect(() => {
    if (!recs.data || !drafts.data) return;
    setQty(Object.fromEntries(recs.data.items.map((r) => [r.product_id, String(r.recommended_qty)])));
    setSelected(new Set(recs.data.items.filter((r) => !draftFor.has(r.product_id)).map((r) => r.product_id)));
  }, [recs.data, drafts.data, draftFor]);

  const items = recs.data?.items ?? [];
  const invalid = (id: number, moq: number) => {
    const v = qty[id];
    return !/^\d+$/.test(v ?? '') || Number(v) < moq;
  };
  const chosen = items.filter((r) => selected.has(r.product_id));
  const chosenCost = chosen.reduce((s, r) => s + (Number(qty[r.product_id]) || 0) * r.unit_cost, 0);
  const anyInvalid = chosen.some((r) => invalid(r.product_id, r.min_order_qty));
  const allChecked = items.length > 0 && chosen.length === items.length;

  async function createDrafts() {
    setSaving(true);
    try {
      const created = await api.post<unknown[]>('/api/purchase-orders/bulk', {
        items: chosen.map((r) => ({ product_id: r.product_id, quantity: Number(qty[r.product_id]) })),
      });
      notify(`${created.length} draft purchase order${created.length === 1 ? '' : 's'} created`);
      refreshCounts();
      navigate('/purchase-orders?status=draft');
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not create orders', 'error');
    } finally {
      setSaving(false);
    }
  }

  const error = recs.error ?? drafts.error;
  return (
    <Page
      title="Reorder planner"
      subtitle="Products at or below their reorder point, after stock already on order"
      actions={
        <a className="btn" href={buildUrl('/api/reports/reorder/export.csv')} download>
          <Download size={15} /> Export CSV
        </a>
      }
    >
      {error && !recs.data ? (
        <ErrorState error={error} onRetry={() => (recs.reload(), drafts.reload())} />
      ) : !recs.data || !drafts.data ? (
        <div className="card card-body">
          <LoadingBlock rows={8} label="Calculating recommendations" />
        </div>
      ) : items.length === 0 ? (
        <div className="card">
          <EmptyState icon={<PackageCheck size={30} />} title="Nothing to reorder">
            Every active product has enough stock and open orders to cover its lead time and safety stock.
          </EmptyState>
        </div>
      ) : (
        <div className="stack">
          <div className="grid grid-kpi">
            <div className="card kpi">
              <div className="kpi-label">Products to reorder</div>
              <div className="kpi-value">{items.length}</div>
              <div className="kpi-foot">
                {recs.data.counts.critical} critical · {recs.data.counts.high} high · {recs.data.counts.medium} medium
              </div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Recommended spend</div>
              <div className="kpi-value">{money(recs.data.total_cost)}</div>
              <div className="kpi-foot">At current unit costs</div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Selected</div>
              <div className="kpi-value">{chosen.length}</div>
              <div className="kpi-foot">{money(chosenCost)} total</div>
            </div>
            <div className="card kpi">
              <div className="kpi-label">Earliest stockout</div>
              <div className="kpi-value">{date(items.reduce((a, r) => (r.stockout_date < a ? r.stockout_date : a), items[0].stockout_date))}</div>
              <div className="kpi-foot">If no stock arrives</div>
            </div>
          </div>

          <Card
            title="Recommendations"
            description="Quantity brings stock up to safety stock plus demand over lead time and target cover, rounded to the minimum order quantity."
            flush
            footer={
              <div className="spread">
                <span className="small muted">
                  Orders are created as drafts. Review and place them from{' '}
                  <Link to="/purchase-orders">Purchase orders</Link>.
                </span>
                <Button variant="primary" icon={<ClipboardCheck size={16} />} disabled={!chosen.length || anyInvalid} loading={saving} onClick={createDrafts}>
                  Create {chosen.length || ''} draft order{chosen.length === 1 ? '' : 's'}
                </Button>
              </div>
            }
          >
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th style={{ width: 36 }}>
                      <input
                        type="checkbox"
                        aria-label="Select all"
                        checked={allChecked}
                        onChange={() => setSelected(allChecked ? new Set() : new Set(items.map((r) => r.product_id)))}
                      />
                    </th>
                    <th>Product</th>
                    <th>Urgency</th>
                    <th className="num">On hand</th>
                    <th className="num">On order</th>
                    <th className="num">Daily demand</th>
                    <th className="num">Lead time</th>
                    <th>Order by</th>
                    <th className="num">Order qty</th>
                    <th className="num">Est. cost</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((r) => {
                    const bad = invalid(r.product_id, r.min_order_qty);
                    const orderIn = daysFromToday(r.order_by_date);
                    const draftQty = draftFor.get(r.product_id);
                    return (
                      <tr key={r.product_id}>
                        <td>
                          <input
                            type="checkbox"
                            aria-label={`Select ${r.name}`}
                            checked={selected.has(r.product_id)}
                            onChange={() => {
                              const next = new Set(selected);
                              if (next.has(r.product_id)) next.delete(r.product_id);
                              else next.add(r.product_id);
                              setSelected(next);
                            }}
                          />
                        </td>
                        <td>
                          <div className="cell-title">{r.name}</div>
                          <div className="cell-sub">
                            {r.supplier_name ?? 'No supplier'} · {r.reason}
                          </div>
                          {draftQty && (
                            <div style={{ marginTop: 4 }}>
                              <Badge tone="info">Draft PO pending: {int(draftQty)} units</Badge>
                            </div>
                          )}
                        </td>
                        <td>
                          <UrgencyBadge urgency={r.urgency} />
                        </td>
                        <td className="num">{int(r.stock_on_hand)}</td>
                        <td className="num">{r.on_order ? int(r.on_order) : '—'}</td>
                        <td className="num">{dec1(r.avg_daily_demand)}</td>
                        <td className="num">{r.lead_time_days} d</td>
                        <td className="nowrap">
                          {orderIn <= 0 ? <strong style={{ color: 'var(--critical-ink)' }}>Today</strong> : date(r.order_by_date)}
                        </td>
                        <td className="num">
                          <input
                            className="input num"
                            style={{ width: 96, textAlign: 'right', height: 32 }}
                            type="number"
                            min={r.min_order_qty}
                            step={r.min_order_qty}
                            aria-label={`Order quantity for ${r.name}`}
                            aria-invalid={bad}
                            title={bad ? `Minimum order quantity is ${r.min_order_qty}` : undefined}
                            value={qty[r.product_id] ?? ''}
                            onChange={(e) => setQty({ ...qty, [r.product_id]: e.target.value })}
                          />
                          {bad && <div className="xs" style={{ color: 'var(--critical-ink)' }}>Min {r.min_order_qty}</div>}
                        </td>
                        <td className="num">{money((Number(qty[r.product_id]) || 0) * r.unit_cost)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </Page>
  );
}
