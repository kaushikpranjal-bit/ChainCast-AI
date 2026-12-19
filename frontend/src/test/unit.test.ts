import { buildUrl } from '../api/client';
import { validateProduct } from '../components/ProductForm';
import { dec1, int, money, pct, setCurrency } from '../lib/format';
import { safeNext } from '../pages/Auth';
import { formatCell } from '../pages/Assistant';
import { validateSupplier } from '../pages/Suppliers';

describe('format', () => {
  it('formats money with sensible precision', () => {
    expect(money(1234.56)).toBe('$1,235');
    expect(money(12.5)).toBe('$12.50');
    expect(money(0)).toBe('$0');
    expect(money(1234.5, true)).toBe('$1,234.50');
    expect(money(null)).toBe('—');
  });
  it('formats numbers', () => {
    expect(int(1234567)).toBe('1,234,567');
    expect(dec1(2)).toBe('2.0');
    expect(pct(12.345)).toBe('12.3%');
    expect(pct(undefined)).toBe('—');
  });
});

describe('buildUrl', () => {
  it('drops empty values and encodes the rest', () => {
    expect(buildUrl('/api/x', { a: '', b: null, c: undefined, d: 'a b&c', e: 0, f: false })).toBe('/api/x?d=a+b%26c&e=0&f=false');
    expect(buildUrl('/api/x')).toBe('/api/x');
  });
});

describe('validateProduct', () => {
  const valid = {
    sku: 'AUD-1',
    name: 'Widget',
    category: 'Audio',
    unit_cost: '5',
    unit_price: '10',
    stock_on_hand: '0',
    min_order_qty: '1',
    target_days_of_cover: '30',
    supplier_id: '',
  };
  it('accepts a valid product', () => {
    expect(validateProduct(valid, true)).toEqual({});
  });
  it('flags each invalid field', () => {
    const e = validateProduct(
      { ...valid, sku: 'x', name: '', unit_cost: '-1', unit_price: 'abc', stock_on_hand: '1.5', min_order_qty: '0', target_days_of_cover: '400' },
      true,
    );
    expect(Object.keys(e).sort()).toEqual(['min_order_qty', 'name', 'sku', 'stock_on_hand', 'target_days_of_cover', 'unit_cost', 'unit_price']);
  });
  it('warns when price is below cost', () => {
    expect(validateProduct({ ...valid, unit_cost: '20', unit_price: '10' }, true).unit_price).toMatch(/below cost/);
  });
  it('does not validate opening stock when editing', () => {
    expect(validateProduct({ ...valid, stock_on_hand: 'x' }, false)).toEqual({});
  });
});

describe('validateSupplier', () => {
  const valid = { name: 'Acme', contact_name: '', email: '', phone: '', country: '', lead_time_days: '7' };
  it('accepts optional fields left blank', () => {
    expect(validateSupplier(valid)).toEqual({});
  });
  it('rejects bad email, phone and lead time', () => {
    const e = validateSupplier({ ...valid, email: 'nope', phone: '<b>', lead_time_days: '-3' });
    expect(Object.keys(e).sort()).toEqual(['email', 'lead_time_days', 'phone']);
  });
});

describe('assistant formatCell', () => {
  it('formats by column meaning', () => {
    expect(formatCell(2080, 'Est. cost')).toBe('$2,080');
    expect(formatCell(1500, 'On hand')).toBe('1,500');
    expect(formatCell('critical', 'Urgency')).toBe('Critical');
    expect(formatCell(null, 'x')).toBe('—');
    expect(formatCell('2026-12-19', 'Order by')).toMatch(/Dec 19, 2026/);
  });
});

describe('business currency', () => {
  afterEach(() => setCurrency('USD', 'US'));

  it('formats money in the business currency and locale', () => {
    setCurrency('INR', 'IN');
    expect(money(1234567)).toBe('₹12,34,567');
    setCurrency('AED', 'AE');
    expect(money(1500)).toMatch(/AED\s?1,500/);
    setCurrency('GBP', 'GB');
    expect(money(12.5)).toBe('£12.50');
  });
});

describe('safeNext', () => {
  it('only allows same-site paths', () => {
    expect(safeNext('/inventory?x=1')).toBe('/inventory?x=1');
    expect(safeNext('//evil.example')).toBe('/');
    expect(safeNext('https://evil.example')).toBe('/');
    expect(safeNext('/\\evil.example')).toBe('/');
    expect(safeNext(null)).toBe('/');
  });
});
