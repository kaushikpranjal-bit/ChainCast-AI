import { Archive, ArchiveRestore, ClipboardPlus, PackagePlus, Pencil, Trash2 } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { ApiError, api } from '../api/client';
import type { InventoryRow, StockAdjustment } from '../api/types';
import { date, dec1, int, money, shortDate } from '../lib/format';
import { useApi } from '../lib/useApi';
import { ChartTooltip, GRID, SERIES, TICK } from './charts';
import { ConfirmDialog, Dialog } from './Dialog';
import { useToast } from './Toast';
import { Badge, Button, ErrorState, Field, LoadingBlock, StatusBadge } from './ui';
import { useAuth } from '../auth/AuthContext';

const REASONS = [
  { value: 'count_correction', label: 'Stock count correction' },
  { value: 'damaged', label: 'Damaged or lost' },
  { value: 'returned', label: 'Customer return' },
  { value: 'received', label: 'Received outside a PO' },
  { value: 'other', label: 'Other' },
];
const REASON_LABEL = Object.fromEntries(REASONS.map((r) => [r.value, r.label]));

function AdjustDialog({
  product,
  open,
  onClose,
  onDone,
}: {
  product: InventoryRow;
  open: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const [direction, setDirection] = useState<'add' | 'remove'>('add');
  const [qty, setQty] = useState('');
  const [reason, setReason] = useState('count_correction');
  const [note, setNote] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const notify = useToast();

  async function submit(e: FormEvent) {
    e.preventDefault();
    const n = Number(qty);
    if (!/^\d+$/.test(qty) || n <= 0) return setError('Enter a whole number greater than 0');
    if (direction === 'remove' && n > product.stock_on_hand)
      return setError(`Only ${int(product.stock_on_hand)} units are on hand`);
    setError(null);
    setSaving(true);
    try {
      await api.post(`/api/products/${product.id}/adjustments`, {
        change: direction === 'add' ? n : -n,
        reason,
        note: note.trim() || null,
      });
      notify(`Stock for ${product.name} ${direction === 'add' ? 'increased' : 'reduced'} by ${int(n)}`);
      setQty('');
      setNote('');
      onDone();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the adjustment');
    } finally {
      setSaving(false);
    }
  }

  const preview = /^\d+$/.test(qty) ? product.stock_on_hand + (direction === 'add' ? 1 : -1) * Number(qty) : null;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      size="sm"
      title="Adjust stock"
      description={`${product.name} · ${int(product.stock_on_hand)} on hand`}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="adjust-form" loading={saving}>
            Save adjustment
          </Button>
        </>
      }
    >
      <form id="adjust-form" className="stack" style={{ gap: 14 }} onSubmit={submit} noValidate>
        <div className="segmented" role="group" aria-label="Adjustment direction">
          <button type="button" aria-pressed={direction === 'add'} onClick={() => setDirection('add')}>
            Add units
          </button>
          <button type="button" aria-pressed={direction === 'remove'} onClick={() => setDirection('remove')}>
            Remove units
          </button>
        </div>
        <Field
          label="Quantity"
          htmlFor="adj-qty"
          error={error ?? undefined}
          hint={preview !== null && preview >= 0 ? `New stock level: ${int(preview)}` : undefined}
        >
          <input
            id="adj-qty"
            className="input"
            type="number"
            min={1}
            step={1}
            inputMode="numeric"
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            aria-invalid={Boolean(error)}
            data-autofocus
          />
        </Field>
        <Field label="Reason" htmlFor="adj-reason">
          <select id="adj-reason" className="select" value={reason} onChange={(e) => setReason(e.target.value)}>
            {REASONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Note (optional)" htmlFor="adj-note">
          <input id="adj-note" className="input" maxLength={240} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}

export function ProductDrawer({
  productId,
  version,
  onClose,
  onEdit,
  onChanged: notifyParent,
}: {
  productId: number | null;
  /** Bumped by the parent after an edit so the drawer refetches. */
  version: number;
  onClose: () => void;
  onEdit: (p: InventoryRow) => void;
  onChanged: () => void;
}) {
  const { can } = useAuth();
  const canCatalog = can('manage_catalog');
  const id = productId;
  const detail = useApi<InventoryRow>(id ? `/api/products/${id}` : null, { v: version });
  const product = detail.data && detail.data.id === id ? detail.data : null;
  const history = useApi<{ date: string; units: number; revenue: number }[]>(id ? `/api/products/${id}/sales-history` : null, {
    days: 90,
  });
  const adjustments = useApi<StockAdjustment[]>(id ? `/api/products/${id}/adjustments` : null);
  const [adjustOpen, setAdjustOpen] = useState(false);
  const [confirm, setConfirm] = useState<'archive' | 'delete' | null>(null);
  const [busy, setBusy] = useState(false);
  const [poQty, setPoQty] = useState<string | null>(null);
  const notify = useToast();

  const onChanged = () => {
    detail.reload();
    notifyParent();
  };

  if (id === null) return null;
  if (!product) {
    return (
      <Dialog open onClose={onClose} variant="drawer" title="Product">
        {detail.error ? (
          <ErrorState error={detail.error} onRetry={detail.reload} />
        ) : (
          <LoadingBlock rows={6} label="Loading product" />
        )}
      </Dialog>
    );
  }
  const p = product;
  const totalUnits = history.data?.reduce((s, d) => s + d.units, 0) ?? 0;

  async function toggleArchive() {
    setBusy(true);
    try {
      await api.put(`/api/products/${p.id}`, {
        sku: p.sku,
        name: p.name,
        category: p.category,
        unit_cost: p.unit_cost,
        unit_price: p.unit_price,
        min_order_qty: p.min_order_qty,
        target_days_of_cover: p.target_days_of_cover,
        supplier_id: p.supplier_id,
        is_active: !p.is_active,
      });
      notify(p.is_active ? `${p.name} archived` : `${p.name} restored`);
      setConfirm(null);
      onChanged();
      onClose();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not update the product', 'error');
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    try {
      await api.del(`/api/products/${p.id}`);
      notify(`${p.name} deleted`);
      setConfirm(null);
      onChanged();
      onClose();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not delete the product', 'error');
      setConfirm(null);
    } finally {
      setBusy(false);
    }
  }

  async function createPo() {
    const n = Number(poQty);
    if (!Number.isInteger(n) || n < p.min_order_qty) {
      notify(`Enter at least the minimum order quantity (${p.min_order_qty})`, 'error');
      return;
    }
    setBusy(true);
    try {
      await api.post('/api/purchase-orders', { product_id: p.id, quantity: n });
      notify(`Draft purchase order created for ${int(n)} × ${p.name}`);
      setPoQty(null);
      onChanged();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not create the order', 'error');
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Dialog
        open={!adjustOpen && !confirm}
        onClose={onClose}
        variant="drawer"
        title={p.name}
        description={
          <span className="row" style={{ gap: 8 }}>
            <span className="mono">{p.sku}</span>· {p.category}
            {!p.is_active && <Badge>Archived</Badge>}
          </span>
        }
        footer={
          canCatalog && (
            <>
              {p.is_active ? (
                <Button variant="ghost" icon={<Archive size={15} />} onClick={() => setConfirm('archive')}>
                  Archive
                </Button>
              ) : (
                <Button variant="ghost" icon={<ArchiveRestore size={15} />} onClick={toggleArchive} loading={busy}>
                  Restore
                </Button>
              )}
              <Button variant="ghost" icon={<Trash2 size={15} />} onClick={() => setConfirm('delete')}>
                Delete
              </Button>
              <span style={{ flex: 1 }} />
              <Button icon={<Pencil size={15} />} onClick={() => onEdit(p)}>
                Edit
              </Button>
            </>
          )
        }
      >
        <div className="stack">
          <div className="spread">
            <StatusBadge status={p.status} />
            {p.is_active && (
              <div className="row">
                {can('adjust_stock') && (
                  <Button size="sm" icon={<PackagePlus size={14} />} onClick={() => setAdjustOpen(true)}>
                    Adjust stock
                  </Button>
                )}
                {can('manage_purchasing') && (
                  <Button size="sm" icon={<ClipboardPlus size={14} />} onClick={() => setPoQty(String(p.min_order_qty))}>
                    Create PO
                  </Button>
                )}
              </div>
            )}
          </div>

          {poQty !== null && (
            <div className="card card-body" style={{ background: 'var(--surface-sunken)' }}>
              <div className="row" style={{ alignItems: 'flex-end' }}>
                <Field
                  label={`Order quantity (min ${p.min_order_qty})`}
                  htmlFor="po-qty"
                  className=""
                  hint={`Cost at ${money(p.unit_cost, true)} each`}
                >
                  <input
                    id="po-qty"
                    className="input"
                    type="number"
                    min={p.min_order_qty}
                    step={1}
                    value={poQty}
                    onChange={(e) => setPoQty(e.target.value)}
                    style={{ width: 160 }}
                  />
                </Field>
                <Button variant="primary" onClick={createPo} loading={busy}>
                  Create draft
                </Button>
                <Button variant="ghost" onClick={() => setPoQty(null)}>
                  Cancel
                </Button>
              </div>
            </div>
          )}

          <dl className="dl">
            <div>
              <dt>On hand</dt>
              <dd>{int(p.stock_on_hand)}</dd>
            </div>
            <div>
              <dt>On order</dt>
              <dd>{int(p.on_order)}</dd>
            </div>
            <div>
              <dt>Average daily demand</dt>
              <dd>{dec1(p.avg_daily_demand)} units</dd>
            </div>
            <div>
              <dt>Days of cover</dt>
              <dd>{p.days_of_cover === null ? '—' : `${dec1(p.days_of_cover)} days`}</dd>
            </div>
            <div>
              <dt>Reorder point</dt>
              <dd>{int(p.reorder_point)}</dd>
            </div>
            <div>
              <dt>Safety stock</dt>
              <dd>{int(p.safety_stock)}</dd>
            </div>
            <div>
              <dt>Supplier</dt>
              <dd>{p.supplier_name ?? 'None'}</dd>
            </div>
            <div>
              <dt>Lead time</dt>
              <dd>{p.lead_time_days} days</dd>
            </div>
            <div>
              <dt>Unit cost / price</dt>
              <dd>
                {money(p.unit_cost, true)} / {money(p.unit_price, true)}
              </dd>
            </div>
            <div>
              <dt>Stock value at cost</dt>
              <dd>{money(p.stock_value)}</dd>
            </div>
          </dl>

          <section>
            <div className="spread" style={{ marginBottom: 8 }}>
              <h3 style={{ fontSize: 'var(--text-md)' }}>Units sold, last 90 days</h3>
              <span className="muted small">{int(totalUnits)} units total</span>
            </div>
            {history.error ? (
              <ErrorState error={history.error} onRetry={history.reload} />
            ) : !history.data ? (
              <LoadingBlock rows={3} />
            ) : (
              <div className="chart" style={{ height: 160 }}>
                <ResponsiveContainer>
                  <BarChart data={history.data} margin={{ top: 4, right: 0, left: -18, bottom: 0 }}>
                    <CartesianGrid vertical={false} stroke={GRID} />
                    <XAxis
                      dataKey="date"
                      tickFormatter={shortDate}
                      tick={TICK}
                      tickLine={false}
                      axisLine={{ stroke: GRID }}
                      minTickGap={36}
                    />
                    <YAxis tick={TICK} tickLine={false} axisLine={false} allowDecimals={false} />
                    <Tooltip
                      cursor={{ fill: 'rgba(0,0,0,0.04)' }}
                      content={<ChartTooltip labelFormatter={(l) => date(l)} valueFormatter={(v) => int(v)} />}
                    />
                    <Bar dataKey="units" name="Units" fill={SERIES[0]} radius={[2, 2, 0, 0]} isAnimationActive={false} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
            <Link to={`/forecast?product=${p.id}`} className="small">
              Open demand forecast
            </Link>
          </section>

          <section>
            <h3 style={{ fontSize: 'var(--text-md)', marginBottom: 8 }}>Stock adjustments</h3>
            {!adjustments.data ? (
              <LoadingBlock rows={2} />
            ) : adjustments.data.length === 0 ? (
              <p className="muted small">No manual adjustments or receipts recorded yet.</p>
            ) : (
              <table className="table table-compact">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Reason</th>
                    <th className="num">Change</th>
                  </tr>
                </thead>
                <tbody>
                  {adjustments.data.map((a) => (
                    <tr key={a.id}>
                      <td className="nowrap">{date(a.created_at)}</td>
                      <td>
                        {REASON_LABEL[a.reason] ?? a.reason}
                        {a.note && <div className="cell-sub">{a.note}</div>}
                      </td>
                      <td className="num" style={{ color: a.change > 0 ? 'var(--good-ink)' : 'var(--critical-ink)' }}>
                        {a.change > 0 ? '+' : '−'}
                        {int(Math.abs(a.change))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </div>
      </Dialog>

      <AdjustDialog
        product={p}
        open={adjustOpen}
        onClose={() => setAdjustOpen(false)}
        onDone={() => {
          adjustments.reload();
          onChanged();
        }}
      />
      <ConfirmDialog
        open={confirm === 'archive'}
        title={`Archive ${p.name}?`}
        message="Archived products are hidden from inventory lists, reorder recommendations and the simulator. Sales history is kept and you can restore it at any time."
        confirmLabel="Archive product"
        busy={busy}
        onConfirm={toggleArchive}
        onCancel={() => setConfirm(null)}
      />
      <ConfirmDialog
        open={confirm === 'delete'}
        title={`Delete ${p.name}?`}
        message="This permanently removes the product. Products with sales or purchase history cannot be deleted; archive them instead."
        confirmLabel="Delete product"
        danger
        busy={busy}
        onConfirm={remove}
        onCancel={() => setConfirm(null)}
      />
    </>
  );
}
