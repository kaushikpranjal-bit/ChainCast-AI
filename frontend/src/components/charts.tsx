import { type ReactNode, useState } from 'react';
import { Card, Segmented } from './ui';

/** Chart colours by role. Series hues follow the validated categorical order. */
export const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac'];
export const GRID = '#e7e7e7';
export const AXIS = '#c2c2c2';
export const TICK = { fill: '#666666', fontSize: 12 };

/** Stable colour per category name so a filter never repaints survivors. */
export function categoryColor(category: string, allCategories: string[]): string {
  const sorted = [...allCategories].sort();
  const idx = sorted.indexOf(category);
  return SERIES[(idx < 0 ? 0 : idx) % SERIES.length];
}

interface TooltipEntry {
  name?: string | number;
  value?: number | string | (number | string)[];
  color?: string;
  dataKey?: string | number;
  payload?: Record<string, unknown>;
}

export function ChartTooltip({
  active,
  payload,
  label,
  labelFormatter,
  valueFormatter,
  hideKeys = [],
}: {
  active?: boolean;
  payload?: TooltipEntry[];
  label?: string | number;
  labelFormatter?: (l: string) => string;
  valueFormatter?: (v: number, key: string) => string;
  hideKeys?: string[];
}) {
  if (!active || !payload?.length) return null;
  const rows = payload.filter((p) => p.value !== undefined && p.value !== null && !hideKeys.includes(String(p.dataKey)));
  if (!rows.length) return null;
  return (
    <div className="chart-tooltip">
      <div className="t-title">{labelFormatter ? labelFormatter(String(label)) : label}</div>
      {rows.map((p) => (
        <div className="t-row" key={String(p.dataKey)}>
          <span>
            <span className="swatch" style={{ background: p.color }} aria-hidden />
            {p.name}
          </span>
          <span>{valueFormatter ? valueFormatter(Number(p.value), String(p.dataKey)) : String(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

export function Legend({ items }: { items: { label: string; color: string; kind?: 'line' | 'band' | 'box' }[] }) {
  return (
    <div className="legend">
      {items.map((i) => (
        <span className="legend-item" key={i.label}>
          <span
            className={`swatch ${i.kind === 'line' ? 'swatch-line' : i.kind === 'band' ? 'swatch-band' : ''}`}
            style={{ background: i.color }}
            aria-hidden
          />
          {i.label}
        </span>
      ))}
    </div>
  );
}

/**
 * Card holding a chart with a table-view twin, so every value is reachable
 * without hover and without relying on colour.
 */
export function ChartCard({
  title,
  description,
  chart,
  table,
  actions,
  legend,
  refreshing,
}: {
  title: string;
  description?: ReactNode;
  chart: ReactNode;
  table: ReactNode;
  actions?: ReactNode;
  legend?: ReactNode;
  refreshing?: boolean;
}) {
  const [view, setView] = useState<'chart' | 'table'>('chart');
  return (
    <Card
      title={title}
      description={description}
      actions={
        <>
          {actions}
          <Segmented
            label={`${title} view`}
            value={view}
            onChange={setView}
            options={[
              { value: 'chart', label: 'Chart' },
              { value: 'table', label: 'Table' },
            ]}
          />
        </>
      }
    >
      <div className={refreshing ? 'refreshing' : undefined}>
        {view === 'chart' ? (
          <>
            {legend && <div style={{ marginBottom: 12 }}>{legend}</div>}
            {chart}
          </>
        ) : (
          <div className="table-wrap" style={{ maxHeight: 340 }}>
            {table}
          </div>
        )}
      </div>
    </Card>
  );
}

