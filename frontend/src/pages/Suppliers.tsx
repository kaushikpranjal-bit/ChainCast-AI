import { Pencil, Plus, Trash2, Truck } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, api } from '../api/client';
import type { Supplier, SupplierPerformance } from '../api/types';
import { ConfirmDialog, Dialog } from '../components/Dialog';
import { Page } from '../components/Layout';
import { useToast } from '../components/Toast';
import { Badge, Button, EmptyState, ErrorState, Field, LoadingBlock } from '../components/ui';
import { dec1, money, pct } from '../lib/format';
import { useApi } from '../lib/useApi';
import { useAuth } from '../auth/AuthContext';

interface FormState {
  name: string;
  contact_name: string;
  email: string;
  phone: string;
  country: string;
  lead_time_days: string;
}
const EMPTY: FormState = { name: '', contact_name: '', email: '', phone: '', country: '', lead_time_days: '14' };

export function validateSupplier(f: FormState): Record<string, string> {
  const e: Record<string, string> = {};
  if (f.name.trim().length < 2) e.name = 'Enter a supplier name';
  if (f.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(f.email.trim())) e.email = 'Enter a valid email address';
  if (f.phone.trim() && !/^[0-9+()\-.\s]+$/.test(f.phone.trim())) e.phone = 'Use digits, spaces and + ( ) - only';
  if (!/^\d+$/.test(f.lead_time_days) || Number(f.lead_time_days) > 365) e.lead_time_days = 'Enter 0–365 days';
  return e;
}

function SupplierForm({
  open,
  supplier,
  onClose,
  onSaved,
}: {
  open: boolean;
  supplier: Supplier | null;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const notify = useToast();

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setForm(
      supplier
        ? {
            name: supplier.name,
            contact_name: supplier.contact_name ?? '',
            email: supplier.email ?? '',
            phone: supplier.phone ?? '',
            country: supplier.country ?? '',
            lead_time_days: String(supplier.lead_time_days),
          }
        : EMPTY,
    );
  }, [open, supplier]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = validateSupplier(form);
    setErrors(v);
    if (Object.keys(v).length) return;
    const body = {
      name: form.name.trim(),
      contact_name: form.contact_name.trim() || null,
      email: form.email.trim() || null,
      phone: form.phone.trim() || null,
      country: form.country.trim() || null,
      lead_time_days: Number(form.lead_time_days),
      reliability: supplier?.reliability ?? 0.95,
    };
    setSaving(true);
    try {
      if (supplier) await api.put(`/api/suppliers/${supplier.id}`, body);
      else await api.post('/api/suppliers', body);
      notify(supplier ? `${body.name} updated` : `${body.name} added`);
      onSaved();
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) setErrors({ name: err.message });
        else if (Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
        else notify(err.message, 'error');
      }
    } finally {
      setSaving(false);
    }
  }

  const input = (key: keyof FormState, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <input
      id={`sf-${key}`}
      className="input"
      value={form[key]}
      onChange={(e) => setForm({ ...form, [key]: e.target.value })}
      aria-invalid={Boolean(errors[key])}
      {...props}
    />
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={supplier ? `Edit ${supplier.name}` : 'Add supplier'}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="supplier-form" loading={saving}>
            {supplier ? 'Save changes' : 'Add supplier'}
          </Button>
        </>
      }
    >
      <form id="supplier-form" className="form-grid" onSubmit={submit} noValidate>
        <Field label="Company name" htmlFor="sf-name" error={errors.name} className="full">
          {input('name', { autoComplete: 'organization' })}
        </Field>
        <Field label="Contact name" htmlFor="sf-contact_name" error={errors.contact_name}>
          {input('contact_name', { autoComplete: 'name' })}
        </Field>
        <Field label="Country" htmlFor="sf-country" error={errors.country}>
          {input('country', { autoComplete: 'country-name' })}
        </Field>
        <Field label="Email" htmlFor="sf-email" error={errors.email}>
          {input('email', { type: 'email', autoComplete: 'email' })}
        </Field>
        <Field label="Phone" htmlFor="sf-phone" error={errors.phone}>
          {input('phone', { type: 'tel', autoComplete: 'tel' })}
        </Field>
        <Field
          label="Quoted lead time (days)"
          htmlFor="sf-lead_time_days"
          error={errors.lead_time_days}
          hint="Days from placing an order to receiving it. Drives reorder points for this supplier's products."
          className="full"
        >
          {input('lead_time_days', { type: 'number', min: 0, max: 365, step: 1, inputMode: 'numeric', style: { maxWidth: 160 } })}
        </Field>
      </form>
    </Dialog>
  );
}

export function SuppliersPage() {
  const suppliers = useApi<Supplier[]>('/api/suppliers');
  const { can } = useAuth();
  const canEdit = can('manage_catalog');
  const showPerf = can('view_analytics');
  const perf = useApi<SupplierPerformance[]>(showPerf ? '/api/reports/suppliers' : null);
  const [editing, setEditing] = useState<Supplier | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Supplier | null>(null);
  const [busy, setBusy] = useState(false);
  const notify = useToast();
  const perfById = new Map(perf.data?.map((p) => [p.supplier_id, p]));

  const reload = () => {
    suppliers.reload();
    perf.reload();
  };

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api.del(`/api/suppliers/${deleting.id}`);
      notify(`${deleting.name} deleted`);
      reload();
    } catch (err) {
      notify(err instanceof ApiError ? err.message : 'Could not delete supplier', 'error');
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  return (
    <Page
      title="Suppliers"
      subtitle="Lead times and delivery performance"
      actions={
        canEdit && (
          <Button variant="primary" icon={<Plus size={16} />} onClick={() => setEditing(null)}>
            Add supplier
          </Button>
        )
      }
    >
      <div className="card">
        {suppliers.error && !suppliers.data ? (
          <div className="card-body">
            <ErrorState error={suppliers.error} onRetry={reload} />
          </div>
        ) : !suppliers.data ? (
          <div className="card-body">
            <LoadingBlock rows={6} label="Loading suppliers" />
          </div>
        ) : suppliers.data.length === 0 ? (
          <EmptyState icon={<Truck size={30} />} title="No suppliers yet">
            {canEdit ? 'Add suppliers so products get lead times and reorder points.' : 'A manager or owner can add suppliers.'}
          </EmptyState>
        ) : (
          <div className={`table-wrap ${suppliers.refreshing ? 'refreshing' : ''}`}>
            <table className="table">
              <thead>
                <tr>
                  <th>Supplier</th>
                  <th>Contact</th>
                  <th className="num">Products</th>
                  <th className="num">Quoted lead time</th>
                  {showPerf && (
                    <>
                      <th className="num">Actual lead time</th>
                      <th className="num">On time</th>
                      <th className="num">Open orders</th>
                    </>
                  )}
                  {canEdit && <th className="right">Actions</th>}
                </tr>
              </thead>
              <tbody>
                {suppliers.data.map((s) => {
                  const p = perfById.get(s.id);
                  const late = p?.on_time_rate_pct !== null && p?.on_time_rate_pct !== undefined && p.on_time_rate_pct < 80;
                  return (
                    <tr key={s.id}>
                      <td>
                        <div className="cell-title">{s.name}</div>
                        <div className="cell-sub">{s.country ?? 'Country not set'}</div>
                      </td>
                      <td>
                        <div>{s.contact_name ?? '—'}</div>
                        {s.email && (
                          <a className="cell-sub" href={`mailto:${s.email}`}>
                            {s.email}
                          </a>
                        )}
                      </td>
                      <td className="num">
                        {s.product_count ? <Link to={`/inventory?supplier=${s.id}`}>{s.product_count}</Link> : 0}
                      </td>
                      <td className="num">{s.lead_time_days} d</td>
                      {showPerf && (
                        <>
                          <td className="num">
                            {p?.avg_actual_lead_time_days != null ? `${dec1(p.avg_actual_lead_time_days)} d` : '—'}
                          </td>
                          <td className="num">
                            {p?.on_time_rate_pct != null ? (
                              late ? (
                                <Badge tone="critical">{pct(p.on_time_rate_pct, 0)}</Badge>
                              ) : (
                                pct(p.on_time_rate_pct, 0)
                              )
                            ) : (
                              '—'
                            )}
                          </td>
                          <td className="num">{p?.open_orders ? `${p.open_orders} · ${money(p.open_order_value)}` : '—'}</td>
                        </>
                      )}
                      {canEdit && (
                        <td className="right nowrap">
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={<Pencil size={14} />}
                            onClick={() => setEditing(s)}
                            aria-label={`Edit ${s.name}`}
                          />
                          <Button
                            size="sm"
                            variant="ghost"
                            icon={<Trash2 size={14} />}
                            onClick={() => setDeleting(s)}
                            aria-label={`Delete ${s.name}`}
                          />
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
      <SupplierForm
        open={editing !== undefined}
        supplier={editing ?? null}
        onClose={() => setEditing(undefined)}
        onSaved={reload}
      />
      <ConfirmDialog
        open={Boolean(deleting)}
        title={`Delete ${deleting?.name}?`}
        message={
          deleting?.product_count
            ? `${deleting.name} still supplies ${deleting.product_count} products. Reassign them first; the delete will be refused otherwise.`
            : 'This supplier will be permanently removed.'
        }
        confirmLabel="Delete supplier"
        danger
        busy={busy}
        onConfirm={remove}
        onCancel={() => setDeleting(null)}
      />
    </Page>
  );
}
