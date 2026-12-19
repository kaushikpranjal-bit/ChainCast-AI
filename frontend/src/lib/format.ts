/**
 * Number and date formatting. Money follows the current business's currency and
 * country (set by the auth provider), so an Indian shop sees ₹12,34,567 and a
 * UAE shop sees AED 1,234,567.
 */

let currencyCode = 'USD';
let locale = 'en-US';
let currency0 = makeCurrency(0);
let currency2 = makeCurrency(2);
let compact = makeCompact();
let integer = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 });
let decimal1 = new Intl.NumberFormat(locale, { maximumFractionDigits: 1, minimumFractionDigits: 1 });

function makeCurrency(digits: number): Intl.NumberFormat {
  const opts: Intl.NumberFormatOptions = { style: 'currency', currency: currencyCode, currencyDisplay: 'narrowSymbol' };
  // Otherwise the currency's own minor units apply (2 for INR, 0 for JPY, 3 for KWD).
  if (digits === 0) opts.maximumFractionDigits = 0;
  return new Intl.NumberFormat(locale, opts);
}

function makeCompact(): Intl.NumberFormat {
  return new Intl.NumberFormat(locale, {
    style: 'currency',
    currency: currencyCode,
    currencyDisplay: 'narrowSymbol',
    notation: 'compact',
    maximumFractionDigits: 1,
  });
}

/** Locale for a business country: English with that country's conventions, e.g. en-IN. */
export function localeFor(country: string | null | undefined): string {
  if (!country) return 'en-US';
  try {
    return Intl.getCanonicalLocales(`en-${country}`)[0];
  } catch {
    return 'en-US';
  }
}

export function setCurrency(code: string, country?: string | null): void {
  currencyCode = code;
  locale = localeFor(country);
  try {
    currency0 = makeCurrency(0);
  } catch {
    // An unknown ISO code (a configured extra) falls back to showing the code itself.
    currencyCode = 'USD';
    currency0 = makeCurrency(0);
  }
  currency2 = makeCurrency(2);
  compact = makeCompact();
  integer = new Intl.NumberFormat(locale, { maximumFractionDigits: 0 });
  decimal1 = new Intl.NumberFormat(locale, { maximumFractionDigits: 1, minimumFractionDigits: 1 });
}

export const currentCurrency = (): string => currencyCode;

export const money = (v: number | null | undefined, precise = false): string =>
  v === null || v === undefined ? '—' : v !== 0 && (precise || Math.abs(v) < 100) ? currency2.format(v) : currency0.format(v);

export const moneyCompact = (v: number): string => compact.format(v);

export const int = (v: number | null | undefined): string => (v === null || v === undefined ? '—' : integer.format(v));

export const dec1 = (v: number | null | undefined): string => (v === null || v === undefined ? '—' : decimal1.format(v));

export const pct = (v: number | null | undefined, digits = 1): string =>
  v === null || v === undefined ? '—' : `${v.toFixed(digits)}%`;

function parseDate(iso: string): Date {
  // Dates from the API are calendar dates; parse as local to avoid timezone shifts.
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}

export const date = (iso: string | null | undefined): string =>
  iso ? parseDate(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '—';

export const shortDate = (iso: string): string => parseDate(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

export const monthLabel = (ym: string): string => {
  const [y, m] = ym.split('-').map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString('en-US', { month: 'short', year: '2-digit' });
};

export const daysFromToday = (iso: string): number => {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((parseDate(iso).getTime() - today.getTime()) / 86_400_000);
};

export const todayIso = (): string => {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
};
