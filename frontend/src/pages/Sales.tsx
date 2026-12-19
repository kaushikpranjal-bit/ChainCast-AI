import { Plus, Receipt, Upload } from 'lucide-react';
import { type FormEvent, useRef, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { InventoryRow, Paged, SalesPage as SalesPageData } from '../api/types';
import { Dialog } from '../components/Dialog';
import { Page, useNavCounts } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Button, EmptyState, ErrorState, Field, LoadingBlock, Pagination } from '../components/ui';
import { date, int, money, todayIso } from '../lib/format';
import { useApi } from '../lib/useApi';
import { useAuth } from '../auth/AuthContext';

const PAGE_SIZE = 50;
const CHANNELS = ['Online', 'Retail', 'Wholesale'];

function useProductOptions(enabled: boolean) {
  return useApi<Paged<InventoryRow>>(enabled ? '/api/products' : null, { page_size: 200, sort: 'name' });
}

function RecordSaleDialog({ open, onClose, onSaved }: { open: boolean; onClose: () => void; onSaved: () => void }) {
  const products = useProductOptions(open);
  const [productId, setProductId] = useState('');
  const [qty, setQty] = useState('1');
  const [saleDate, setSaleDate] = useState(todayIso());
  const [channel, setChannel] = useState('Online');
  const [price, setPrice] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const notify = useToast();
  const product = products.data?.items.find((p) => String(p.id) === productId);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const v: Record<string, string> = {};
    if (!product) v.product_id = 'Choose a product';
    if (!/^\d+$/.test(qty) || Number(qty) < 1) v.quantity = 'Enter a whole number of 1 or more';
    else if (product && Number(qty) > product.stock_on_hand) v.quantity = `Only ${int(product.stock_on_hand)} in stock`;
    if (!saleDate) v.sale_date = 'Choose a date';
    else if (saleDate > todayIso()) v.sale_date = 'Date cannot be in the future';
    if (price && (Number.isNaN(Number(price)) || Number(price) < 0)) v.unit_price = 'Enter 0 or more';
    setErrors(v);
    if (Object.keys(v).length) return;
    setSaving(true);
    try {
      await api.post('/api/sales', {
        product_id: Number(productId),
        quantity: Number(qty),
        sale_date: saleDate,
        channel,
        unit_price: price ? Number(price) : null,
      });
      notify(`Sale recorded: ${qty} × ${product!.name}`);
      setQty('1');
      setPrice('');
      onSaved();
      onClose();
    } catch (err) {
      if (err instanceof ApiError && Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
      else setErrors({ quantity: err instanceof ApiError ? err.message : 'Could not record the sale' });
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Record sale"
      description="The quantity is deducted from stock on hand."
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="sale-form" loading={saving}>
            Record sale
          </Button>
        </>
      }
    >
      <form id="sale-form" className="form-grid" onSubmit={submit} noValidate>
        <Field
          label="Product"
          htmlFor="sale-product"
          error={errors.product_id}
          className="full"
          hint={product ? `${int(product.stock_on_hand)} in stock · list price ${money(product.unit_price, true)}` : undefined}
        >
          <select
            id="sale-product"
            className="select"
            value={productId}
            onChange={(e) => setProductId(e.target.value)}
            aria-invalid={Boolean(errors.product_id)}
            data-autofocus
          >
            <option value="">{products.data ? 'Choose a product' : 'Loading products…'}</option>
            {products.data?.items.map((p) => (
              <option key={p.id} value={p.id} disabled={p.stock_on_hand === 0}>
                {p.name} ({p.sku}){p.stock_on_hand === 0 ? ' — out of stock' : ''}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Quantity" htmlFor="sale-qty" error={errors.quantity}>
          <input
            id="sale-qty"
            className="input"
            type="number"
            min={1}
            step={1}
            value={qty}
            onChange={(e) => setQty(e.target.value)}
            aria-invalid={Boolean(errors.quantity)}
          />
        </Field>
        <Field label="Date" htmlFor="sale-date" error={errors.sale_date}>
          <input
            id="sale-date"
            className="input"
            type="date"
            max={todayIso()}
            value={saleDate}
            onChange={(e) => setSaleDate(e.target.value)}
            aria-invalid={Boolean(errors.sale_date)}
          />
        </Field>
        <Field label="Channel" htmlFor="sale-channel">
          <select id="sale-channel" className="select" value={channel} onChange={(e) => setChannel(e.target.value)}>
            {CHANNELS.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </Field>
        <Field
          label="Unit price (optional)"
          htmlFor="sale-price"
          error={errors.unit_price}
          hint="Leave blank to use the list price"
        >
          <input
            id="sale-price"
            className="input"
            type="number"
            min={0}
            step="0.01"
            value={price}
            onChange={(e) => setPrice(e.target.value)}
            placeholder={product ? String(product.unit_price) : ''}
          />
        </Field>
      </form>
    </Dialog>
  );
}

function ImportDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ imported: number; skipped: number; errors: string[] } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reset = () => {
    setFile(null);
    setResult(null);
    setError(null);
    if (fileRef.current) fileRef.current.value = '';
  };

  async function upload() {
    if (!file) return setError('Choose a CSV file');
    if (file.size > 2 * 1024 * 1024) return setError('File is larger than 2 MB');
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append('file', file);
    try {
      const res = await api.upload<{ imported: number; skipped: number; errors: string[] }>('/api/sales/import', form);
      setResult(res);
      if (res.imported) onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Upload failed');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={() => {
        reset();
        onClose();
      }}
      title="Import sales history"
      description="Imported rows are added to sales history for analytics and forecasting. They do not change stock on hand."
      footer={
        result ? (
          <Button
            variant="primary"
            onClick={() => {
              reset();
              onClose();
            }}
          >
            Done
          </Button>
        ) : (
          <>
            <Button onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button variant="primary" icon={<Upload size={15} />} onClick={upload} loading={busy} disabled={!file}>
              Import
            </Button>
          </>
        )
      }
    >
      {result ? (
        <div className="stack" style={{ gap: 12 }}>
          <div className={`alert ${result.skipped ? 'alert-warning' : 'alert-info'}`} role="status">
            Imported {int(result.imported)} row{result.imported === 1 ? '' : 's'}
            {result.skipped ? `, skipped ${int(result.skipped)}` : ''}.
          </div>
          {result.errors.length > 0 && (
            <ul className="small" style={{ margin: 0, paddingLeft: 18, maxHeight: 200, overflowY: 'auto' }}>
              {result.errors.map((e) => (
                <li key={e}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="stack" style={{ gap: 12 }}>
          <Field label="CSV file" htmlFor="import-file" error={error ?? undefined}>
            <input
              id="import-file"
              ref={fileRef}
              className="input"
              style={{ paddingTop: 6 }}
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </Field>
          <div className="small muted">
            Required columns: <code>date</code> (YYYY-MM-DD), <code>sku</code>, <code>quantity</code>. Optional:{' '}
            <code>unit_price</code>, <code>channel</code> (Online, Retail or Wholesale). Up to 20,000 rows and 2 MB.
          </div>
          <pre
            className="mono xs"
            style={{
              margin: 0,
              padding: 10,
              background: 'var(--surface-sunken)',
              border: '1px solid var(--border)',
              borderRadius: 6,
            }}
          >
            date,sku,quantity,unit_price,channel{'\n'}2026-11-02,AUD-1001,3,79.00,Online
          </pre>
        </div>
      )}
    </Dialog>
  );
}

export function SalesPage() {
  const { can } = useAuth();
  const [page, setPage] = useState(1);
  const [productId, setProductId] = useState('');
  const [channel, setChannel] = useState('');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [dialog, setDialog] = useState<'record' | 'import' | null>(null);
  const refreshCounts = useNavCounts();
  const products = useProductOptions(true);
  const rangeError = start && end && start > end ? 'Start date must be on or before end date' : null;
  const sales = useApi<SalesPageData>(rangeError ? null : '/api/sales', {
    page,
    page_size: PAGE_SIZE,
    product_id: productId,
    channel,
    start,
    end,
  });
  const onFilter = (fn: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    fn(e.target.value);
    setPage(1);
  };
  const changed = () => {
    sales.reload();
    refreshCounts();
  };

  return (
    <Page
      title="Sales"
      subtitle="Transactions feeding demand forecasts"
      actions={
        <>
          {can('import_data') && (
            <Button icon={<Upload size={15} />} onClick={() => setDialog('import')}>
              Import CSV
            </Button>
          )}
          {can('record_sales') && (
            <Button variant="primary" icon={<Plus size={16} />} onClick={() => setDialog('record')}>
              Record sale
            </Button>
          )}
        </>
      }
    >
      <div className="card">
        <div className="card-body" style={{ paddingBottom: 14 }}>
          <div className="toolbar">
            <select
              className="select"
              aria-label="Filter by product"
              value={productId}
              onChange={onFilter(setProductId)}
              style={{ maxWidth: 280 }}
            >
              <option value="">All products</option>
              {products.data?.items.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <select className="select" aria-label="Filter by channel" value={channel} onChange={onFilter(setChannel)}>
              <option value="">All channels</option>
              {CHANNELS.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
            <label className="row small">
              From
              <input
                className="input"
                type="date"
                value={start}
                max={end || todayIso()}
                onChange={onFilter(setStart)}
                aria-label="Start date"
                style={{ width: 150 }}
              />
            </label>
            <label className="row small">
              To
              <input
                className="input"
                type="date"
                value={end}
                min={start || undefined}
                max={todayIso()}
                onChange={onFilter(setEnd)}
                aria-label="End date"
                style={{ width: 150 }}
              />
            </label>
            {sales.data && (
              <span className="small muted" style={{ marginLeft: 'auto' }}>
                {int(sales.data.units)} units · {money(sales.data.revenue)} in selection
              </span>
            )}
          </div>
          {rangeError && (
            <div className="alert alert-error" role="alert" style={{ marginTop: 12 }}>
              {rangeError}
            </div>
          )}
        </div>
        {rangeError ? null : sales.error && !sales.data ? (
          <div className="card-body">
            <ErrorState error={sales.error} onRetry={sales.reload} />
          </div>
        ) : !sales.data ? (
          <div className="card-body">
            <LoadingBlock rows={10} label="Loading sales" />
          </div>
        ) : sales.data.items.length === 0 ? (
          <EmptyState icon={<Receipt size={30} />} title="No sales match these filters" />
        ) : (
          <div className={sales.refreshing ? 'refreshing' : undefined}>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Product</th>
                    <th>Channel</th>
                    <th className="num">Qty</th>
                    <th className="num">Unit price</th>
                    <th className="num">Revenue</th>
                  </tr>
                </thead>
                <tbody>
                  {sales.data.items.map((s) => (
                    <tr key={s.id}>
                      <td className="nowrap">{date(s.sale_date)}</td>
                      <td>
                        <div className="cell-title">{s.product_name}</div>
                        <div className="cell-sub mono">{s.sku}</div>
                      </td>
                      <td>{s.channel}</td>
                      <td className="num">{int(s.quantity)}</td>
                      <td className="num">{money(s.unit_price, true)}</td>
                      <td className="num">{money(s.revenue, true)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination page={page} pageSize={PAGE_SIZE} total={sales.data.total} onPage={setPage} noun="sales" />
          </div>
        )}
      </div>
      <RecordSaleDialog open={dialog === 'record'} onClose={() => setDialog(null)} onSaved={changed} />
      <ImportDialog open={dialog === 'import'} onClose={() => setDialog(null)} onDone={changed} />
    </Page>
  );
}
