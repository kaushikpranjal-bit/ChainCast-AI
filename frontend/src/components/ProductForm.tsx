import { type FormEvent, useEffect, useState } from 'react';
import { ApiError, api } from '../api/client';
import type { InventoryRow, Supplier } from '../api/types';
import { currentCurrency } from '../lib/format';
import { useApi } from '../lib/useApi';
import { Dialog } from './Dialog';
import { useToast } from './Toast';
import { Button, Field } from './ui';

interface FormState {
  sku: string;
  name: string;
  category: string;
  unit_cost: string;
  unit_price: string;
  stock_on_hand: string;
  min_order_qty: string;
  target_days_of_cover: string;
  supplier_id: string;
}

const EMPTY: FormState = {
  sku: '',
  name: '',
  category: '',
  unit_cost: '',
  unit_price: '',
  stock_on_hand: '0',
  min_order_qty: '1',
  target_days_of_cover: '30',
  supplier_id: '',
};

export function validateProduct(f: FormState, isNew: boolean): Record<string, string> {
  const e: Record<string, string> = {};
  if (!/^[A-Za-z0-9][A-Za-z0-9\-_.]{1,39}$/.test(f.sku.trim()))
    e.sku = 'Use 2–40 letters, numbers, dashes, dots or underscores';
  if (f.name.trim().length < 2) e.name = 'Enter a product name';
  if (f.category.trim().length < 2) e.category = 'Enter a category';
  const cost = Number(f.unit_cost);
  const price = Number(f.unit_price);
  if (f.unit_cost === '' || Number.isNaN(cost) || cost < 0) e.unit_cost = 'Enter a cost of 0 or more';
  if (f.unit_price === '' || Number.isNaN(price) || price < 0) e.unit_price = 'Enter a price of 0 or more';
  if (!e.unit_cost && !e.unit_price && price < cost) e.unit_price = 'Price is below cost; every sale would lose money';
  const whole = (v: string, min: number) => /^\d+$/.test(v) && Number(v) >= min;
  if (isNew && !whole(f.stock_on_hand, 0)) e.stock_on_hand = 'Enter a whole number of 0 or more';
  if (!whole(f.min_order_qty, 1)) e.min_order_qty = 'Enter a whole number of 1 or more';
  if (!whole(f.target_days_of_cover, 1) || Number(f.target_days_of_cover) > 365) e.target_days_of_cover = 'Enter 1–365 days';
  return e;
}

export function ProductForm({
  open,
  product,
  categories,
  onClose,
  onSaved,
}: {
  open: boolean;
  product?: InventoryRow | null;
  categories: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const isNew = !product;
  const [form, setForm] = useState<FormState>(EMPTY);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const suppliers = useApi<Supplier[]>(open ? '/api/suppliers' : null);
  const notify = useToast();

  useEffect(() => {
    if (!open) return;
    setErrors({});
    setFormError(null);
    setForm(
      product
        ? {
            sku: product.sku,
            name: product.name,
            category: product.category,
            unit_cost: String(product.unit_cost),
            unit_price: String(product.unit_price),
            stock_on_hand: String(product.stock_on_hand),
            min_order_qty: String(product.min_order_qty),
            target_days_of_cover: String(product.target_days_of_cover),
            supplier_id: product.supplier_id ? String(product.supplier_id) : '',
          }
        : EMPTY,
    );
  }, [open, product]);

  const set = (key: keyof FormState) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm((f) => ({ ...f, [key]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = validateProduct(form, isNew);
    setErrors(v);
    setFormError(null);
    if (Object.keys(v).length) return;
    const body = {
      sku: form.sku.trim(),
      name: form.name.trim(),
      category: form.category.trim(),
      unit_cost: Number(form.unit_cost),
      unit_price: Number(form.unit_price),
      min_order_qty: Number(form.min_order_qty),
      target_days_of_cover: Number(form.target_days_of_cover),
      supplier_id: form.supplier_id ? Number(form.supplier_id) : null,
      is_active: product?.is_active ?? true,
      ...(isNew ? { stock_on_hand: Number(form.stock_on_hand) } : {}),
    };
    setSaving(true);
    try {
      if (isNew) await api.post('/api/products', body);
      else await api.put(`/api/products/${product!.id}`, body);
      notify(isNew ? `${body.name} added` : `${body.name} updated`);
      onSaved();
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) setErrors({ sku: err.message });
        else if (Object.keys(err.fieldErrors).length) setErrors(err.fieldErrors);
        else setFormError(err.message);
      }
    } finally {
      setSaving(false);
    }
  }

  const input = (key: keyof FormState, props: React.InputHTMLAttributes<HTMLInputElement> = {}) => (
    <input
      id={`pf-${key}`}
      className="input"
      value={form[key]}
      onChange={set(key)}
      aria-invalid={Boolean(errors[key])}
      aria-describedby={errors[key] ? `pf-${key}-error` : undefined}
      {...props}
    />
  );

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={isNew ? 'Add product' : `Edit ${product?.name}`}
      description={isNew ? 'New products start with the stock level you enter here.' : 'Stock changes are made with Adjust stock, so they are audited.'}
      footer={
        <>
          <Button onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" form="product-form" loading={saving}>
            {isNew ? 'Add product' : 'Save changes'}
          </Button>
        </>
      }
    >
      <form id="product-form" className="form-grid" onSubmit={submit} noValidate>
        {formError && (
          <div className="alert alert-error full" role="alert">
            {formError}
          </div>
        )}
        <Field label="SKU" htmlFor="pf-sku" error={errors.sku}>
          {input('sku', { autoComplete: 'off', placeholder: 'e.g. AUD-1010', 'data-autofocus': true } as never)}
        </Field>
        <Field label="Category" htmlFor="pf-category" error={errors.category}>
          {input('category', { list: 'pf-categories', autoComplete: 'off' })}
          <datalist id="pf-categories">
            {categories.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
        </Field>
        <Field label="Product name" htmlFor="pf-name" error={errors.name} className="full">
          {input('name', { autoComplete: 'off' })}
        </Field>
        <Field label={`Unit cost (${currentCurrency()})`} htmlFor="pf-unit_cost" error={errors.unit_cost}>
          {input('unit_cost', { type: 'number', min: 0, step: '0.01', inputMode: 'decimal' })}
        </Field>
        <Field label={`Selling price (${currentCurrency()})`} htmlFor="pf-unit_price" error={errors.unit_price}>
          {input('unit_price', { type: 'number', min: 0, step: '0.01', inputMode: 'decimal' })}
        </Field>
        <Field label="Supplier" htmlFor="pf-supplier_id" className="full" hint="Lead time comes from the supplier and drives reorder points.">
          <select id="pf-supplier_id" className="select" value={form.supplier_id} onChange={set('supplier_id')}>
            <option value="">No supplier</option>
            {suppliers.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.lead_time_days}-day lead time)
              </option>
            ))}
          </select>
        </Field>
        {isNew && (
          <Field label="Opening stock" htmlFor="pf-stock_on_hand" error={errors.stock_on_hand}>
            {input('stock_on_hand', { type: 'number', min: 0, step: 1, inputMode: 'numeric' })}
          </Field>
        )}
        <Field label="Minimum order qty" htmlFor="pf-min_order_qty" error={errors.min_order_qty}>
          {input('min_order_qty', { type: 'number', min: 1, step: 1, inputMode: 'numeric' })}
        </Field>
        <Field
          label="Target days of cover"
          htmlFor="pf-target_days_of_cover"
          error={errors.target_days_of_cover}
          hint="How long each replenishment should last"
          className={isNew ? 'full' : undefined}
        >
          {input('target_days_of_cover', { type: 'number', min: 1, max: 365, step: 1, inputMode: 'numeric' })}
        </Field>
      </form>
    </Dialog>
  );
}
