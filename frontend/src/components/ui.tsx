import {
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleSlash,
  PackageX,
  RefreshCw,
  TrendingDown,
} from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import type { ApiError } from '../api/client';
import type { StockStatus, Urgency } from '../api/types';
import { int } from '../lib/format';

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

export function Button({
  variant = 'secondary',
  size,
  loading,
  icon,
  children,
  className = '',
  disabled,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: 'sm';
  loading?: boolean;
  icon?: ReactNode;
}) {
  const classes = ['btn', variant !== 'secondary' && `btn-${variant}`, size && `btn-${size}`, !children && 'btn-icon', className]
    .filter(Boolean)
    .join(' ');
  return (
    <button type="button" className={classes} disabled={disabled || loading} aria-busy={loading || undefined} {...rest}>
      {loading ? <span className="spinner" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function Card({
  title,
  description,
  actions,
  children,
  flush,
  footer,
  className = '',
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  flush?: boolean;
  footer?: ReactNode;
  className?: string;
}) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <header className="card-header">
          <div>
            {title && <h2>{title}</h2>}
            {description && <p>{description}</p>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </header>
      )}
      <div className={flush ? 'card-flush' : 'card-body'} style={flush && title ? { marginTop: 12 } : undefined}>
        {children}
      </div>
      {footer && <div className="card-footer">{footer}</div>}
    </section>
  );
}

export const STATUS_META: Record<StockStatus, { label: string; tone: string; icon: ReactNode; color: string }> = {
  out_of_stock: { label: 'Out of stock', tone: 'critical', icon: <PackageX />, color: 'var(--critical)' },
  low_stock: { label: 'Low stock', tone: 'serious', icon: <AlertTriangle />, color: 'var(--serious)' },
  healthy: { label: 'Healthy', tone: 'good', icon: <CheckCircle2 />, color: 'var(--good)' },
  overstock: { label: 'Overstock', tone: 'warning', icon: <TrendingDown />, color: 'var(--warning)' },
  no_demand: { label: 'No demand', tone: 'neutral', icon: <CircleSlash />, color: '#9aa3ad' },
};

export function StatusBadge({ status }: { status: StockStatus }) {
  const meta = STATUS_META[status];
  return (
    <span className={`badge badge-${meta.tone}`}>
      {meta.icon}
      {meta.label}
    </span>
  );
}

const URGENCY_META: Record<Urgency, { label: string; tone: string }> = {
  critical: { label: 'Critical', tone: 'critical' },
  high: { label: 'High', tone: 'serious' },
  medium: { label: 'Medium', tone: 'warning' },
};

export function UrgencyBadge({ urgency }: { urgency: Urgency }) {
  const meta = URGENCY_META[urgency];
  return (
    <span className={`badge badge-${meta.tone}`}>
      {urgency === 'medium' ? <AlertCircle /> : <AlertTriangle />}
      {meta.label}
    </span>
  );
}

export function Badge({ tone = 'neutral', children }: { tone?: string; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function EmptyState({ icon, title, children }: { icon?: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      {icon}
      <h3>{title}</h3>
      {children && <div className="small">{children}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: ApiError | Error; onRetry?: () => void }) {
  return (
    <div className="alert alert-error" role="alert">
      <AlertCircle size={18} />
      <div style={{ flex: 1 }}>
        <strong>Couldn't load this data.</strong> <span>{error.message}</span>
      </div>
      {onRetry && (
        <Button size="sm" icon={<RefreshCw size={14} />} onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function Skeleton({ height = 16, width = '100%', style }: { height?: number; width?: number | string; style?: React.CSSProperties }) {
  return <div className="skeleton" style={{ height, width, ...style }} aria-hidden />;
}

export function LoadingBlock({ rows = 5, label = 'Loading' }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-live="polite" className="stack" style={{ gap: 10 }}>
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} height={18} width={`${100 - ((i * 13) % 35)}%`} />
      ))}
    </div>
  );
}

export function Field({
  label,
  htmlFor,
  error,
  hint,
  children,
  className = '',
}: {
  label: string;
  htmlFor: string;
  error?: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`field ${className}`}>
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {error ? (
        <span className="error" id={`${htmlFor}-error`} role="alert">
          {error}
        </span>
      ) : (
        hint && (
          <span className="hint" id={`${htmlFor}-hint`}>
            {hint}
          </span>
        )
      )}
    </div>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onPage,
  noun = 'items',
}: {
  page: number;
  pageSize: number;
  total: number;
  onPage: (page: number) => void;
  noun?: string;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  return (
    <nav className="pagination" aria-label="Pagination">
      <span>
        {int(from)}–{int(to)} of {int(total)} {noun}
      </span>
      <div className="row">
        <Button size="sm" icon={<ChevronLeft size={14} />} disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page" />
        <span>
          Page {page} of {pages}
        </span>
        <Button size="sm" icon={<ChevronRight size={14} />} disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page" />
      </div>
    </nav>
  );
}

export interface SortState {
  key: string;
  order: 'asc' | 'desc';
}

export function SortHeader({
  label,
  sortKey,
  sort,
  onSort,
  numeric,
}: {
  label: string;
  sortKey: string;
  sort: SortState;
  onSort: (s: SortState) => void;
  numeric?: boolean;
}) {
  const active = sort.key === sortKey;
  const next: SortState = { key: sortKey, order: active && sort.order === 'asc' ? 'desc' : active ? 'asc' : numeric ? 'desc' : 'asc' };
  const Icon = !active ? ArrowUpDown : sort.order === 'asc' ? ArrowUp : ArrowDown;
  return (
    <th className={numeric ? 'num' : undefined} aria-sort={active ? (sort.order === 'asc' ? 'ascending' : 'descending') : 'none'}>
      <button className="sort-btn" onClick={() => onSort(next)}>
        {label}
        <Icon size={12} aria-hidden style={{ opacity: active ? 1 : 0.4 }} />
      </button>
    </th>
  );
}

export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  label,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} type="button" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Delta({ value, suffix = '%', invert = false }: { value: number | null; suffix?: string; invert?: boolean }) {
  if (value === null) return <span className="delta flat">—</span>;
  const good = invert ? value < 0 : value > 0;
  const cls = value === 0 ? 'flat' : good ? 'up' : 'down';
  const Icon = value >= 0 ? ArrowUp : ArrowDown;
  return (
    <span className={`delta ${cls}`}>
      <Icon size={13} aria-hidden />
      <span className="sr-only">{value >= 0 ? 'up' : 'down'}</span>
      {Math.abs(value).toFixed(1)}
      {suffix}
    </span>
  );
}
